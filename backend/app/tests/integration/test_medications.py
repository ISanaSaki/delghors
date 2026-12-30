import asyncio
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.deps import get_now
from app.core.errors import AppError
from app.main import app
from app.modules.auth.models import AuthSession, User
from app.modules.auth.service import AuthContext
from app.modules.medications import service as medications_service
from app.modules.medications.schemas import ScheduleCreateRequest
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    FakeClock,
    activate_profile,
    bearer,
    fetch_rows,
    insert_dose,
    insert_elder_session,
    insert_medication,
    insert_schedule,
    register_companion,
)

API = "/api/v1"
TODAY = FIXED_NOW.date().isoformat()


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def _register(client: TestClient) -> str:
    response = register_companion(client)
    assert response.status_code == 201, response.text
    client.cookies.clear()
    return response.json()["access_token"]


def _create_profile(
    client: TestClient, token: str, *, timezone: str = "Asia/Tehran"
) -> str:
    response = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": "مادر", "timezone": timezone},
        headers=bearer(token),
    )
    assert response.status_code == 201, response.text
    return response.json()["profile"]["id"]


def _schedule(
    *,
    times: list[str] | None = None,
    weekdays: list[int] | None = None,
    start_date: str = TODAY,
    end_date: str | None = None,
    amount: str = "۱ قرص",
) -> dict[str, Any]:
    return {
        "dose_amount": amount,
        "times": ["08:00"] if times is None else times,
        "weekdays": [1, 2, 3, 4, 5, 6, 7] if weekdays is None else weekdays,
        "start_date": start_date,
        "end_date": end_date,
    }


def _count(database_url: str, table: str, where: str = "", **params: Any) -> int:
    query = f"SELECT count(*) AS total FROM {table}"
    if where:
        query += f" WHERE {where}"
    return int(fetch_rows(database_url, query, **params)[0]["total"])


def test_medication_crud_pagination_and_archive(
    client: TestClient, database_url: str
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)

    created = []
    for name in ("داروی ب", "داروی الف"):
        response = client.post(
            f"{API}/care-profiles/{profile_id}/medications",
            json={"name": name, "notes": "  توضیح  "},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        created.append(response.json())
    first = created[0]
    second = created[1]
    assert first["compartment_number"] is None
    assert first["status"] == "active"

    listed = client.get(
        f"{API}/care-profiles/{profile_id}/medications?limit=1&offset=0",
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["name"] == "داروی الف"
    assert listed.json()["meta"] == {"limit": 1, "offset": 0, "total": 2}

    medication_id = first["id"]
    read = client.get(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        headers=headers,
    )
    assert read.status_code == 200
    updated = client.patch(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        json={"name": "  نام تازه  "},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "نام تازه"

    schedule = client.post(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}/schedules",
        json=_schedule(),
        headers=headers,
    )
    assert schedule.status_code == 201, schedule.text
    assert _count(database_url, "dose_events") == 0
    archived = client.delete(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        headers=headers,
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert archived.json()["compartment_number"] is None
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'medication.created' AND "
            "care_profile_id = CAST(:profile_id AS uuid)",
            profile_id=profile_id,
        )
        == 2
    )
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'medication.updated' AND target_id = CAST(:target_id AS uuid)",
            target_id=medication_id,
        )
        == 1
    )
    archived_edit = client.patch(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        json={"name": "نباید ویرایش شود"},
        headers=headers,
    )
    assert archived_edit.status_code == 409
    assert archived_edit.json()["error"]["code"] == "medication_archived"
    archived_schedule = client.post(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}/schedules",
        json=_schedule(times=["09:00"]),
        headers=headers,
    )
    assert archived_schedule.status_code == 409
    assert archived_schedule.json()["error"]["code"] == "medication_archived"
    assert (
        _count(
            database_url,
            "schedules",
            "medication_id = CAST(:medication_id AS uuid) AND cancelled_at IS NOT NULL",
            medication_id=medication_id,
        )
        == 1
    )
    assert (
        _count(
            database_url,
            "audit_logs",
            "target_id = CAST(:target_id AS uuid) AND action = 'medication.archived'",
            target_id=medication_id,
        )
        == 1
    )
    repeated = client.delete(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        headers=headers,
    )
    assert repeated.status_code == 200
    assert (
        _count(
            database_url,
            "audit_logs",
            "target_id = CAST(:target_id AS uuid) AND action = 'medication.archived'",
            target_id=medication_id,
        )
        == 1
    )
    archived_list = client.get(
        f"{API}/care-profiles/{profile_id}/medications?status=archived",
        headers=headers,
    )
    assert [item["id"] for item in archived_list.json()["items"]] == [medication_id]
    assert second["id"] != medication_id


def test_schedule_validation_and_duplicate_slot_boundaries(
    client: TestClient,
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "دارو"},
        headers=headers,
    ).json()
    path = f"{API}/care-profiles/{profile_id}/medications/{medication['id']}/schedules"

    invalid = (
        (_schedule(times=[]), "times"),
        (_schedule(times=["24:00"]), "times"),
        (_schedule(times=["08:00", "08:00"]), "times"),
        (_schedule(times=[f"{hour:02}:00" for hour in range(13)]), "times"),
        (_schedule(weekdays=[]), "weekdays"),
        (_schedule(weekdays=[1, 1]), "weekdays"),
        (_schedule(weekdays=[8]), "weekdays"),
        (_schedule(weekdays=[True]), "weekdays"),
        (_schedule(amount="  "), "dose_amount"),
        (_schedule(amount="x" * 81), "dose_amount"),
        (_schedule(start_date="2026-12-29", end_date="2026-12-28"), "end_date"),
    )
    for payload, field in invalid:
        response = client.post(path, json=payload, headers=headers)
        assert response.status_code == 422, response.text
        assert any(
            error["field"].split(".", 1)[0] == field
            for error in response.json()["error"]["details"]
        )

    for payload in (
        {"name": " "},
        {"name": "x" * 121},
        {"name": "معتبر", "notes": "x" * 1001},
    ):
        response = client.post(
            f"{API}/care-profiles/{profile_id}/medications",
            json=payload,
            headers=headers,
        )
        assert response.status_code == 422, response.text

    first = client.post(
        path,
        json=_schedule(
            times=["08:00"],
            weekdays=[1],
            start_date="2026-12-28",
            end_date="2026-12-28",
        ),
        headers=headers,
    )
    assert first.status_code == 201, first.text
    disjoint = client.post(
        path,
        json=_schedule(
            times=["08:00"],
            weekdays=[1],
            start_date="2026-12-29",
            end_date="2026-12-30",
        ),
        headers=headers,
    )
    assert disjoint.status_code == 201, disjoint.text
    conflict = client.post(
        path,
        json=_schedule(
            times=["08:00"],
            weekdays=[1],
            start_date="2026-12-28",
        ),
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "duplicate_schedule"
    assert conflict.json()["error"]["details"] == {
        "conflicting_schedule_ids": [first.json()["id"]]
    }
    other_medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "داروی دیگر"},
        headers=headers,
    ).json()
    other_medicine_schedule = client.post(
        f"{API}/care-profiles/{profile_id}/medications/"
        f"{other_medication['id']}/schedules",
        json=_schedule(times=["08:00"], weekdays=[1], start_date="2026-12-28"),
        headers=headers,
    )
    assert other_medicine_schedule.status_code == 201
    cancelled_first = client.delete(
        f"{API}/care-profiles/{profile_id}/schedules/{first.json()['id']}",
        headers=headers,
    )
    assert cancelled_first.status_code == 200
    allowed_after_cancel = client.post(
        path,
        json=_schedule(times=["08:00"], weekdays=[1], start_date="2026-12-28"),
        headers=headers,
    )
    assert allowed_after_cancel.status_code == 201, allowed_after_cancel.text


def test_schedule_edit_conflict_and_cancel_listing(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "دارو"},
        headers=headers,
    ).json()
    activate_profile(database_url, profile_id)
    med_id = medication["id"]
    schedules_path = f"{API}/care-profiles/{profile_id}/medications/{med_id}/schedules"
    first = client.post(
        schedules_path,
        json=_schedule(times=["08:00"], weekdays=[1]),
        headers=headers,
    )
    second = client.post(
        schedules_path,
        json=_schedule(times=["09:00"], weekdays=[1]),
        headers=headers,
    )
    assert first.status_code == second.status_code == 201

    conflict = client.patch(
        f"{API}/care-profiles/{profile_id}/schedules/{second.json()['id']}",
        json={"times": ["08:00"]},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["details"]["conflicting_schedule_ids"] == [
        first.json()["id"]
    ]
    assert conflict.json()["error"]["code"] == "duplicate_schedule"
    invalid_range = client.patch(
        f"{API}/care-profiles/{profile_id}/schedules/{second.json()['id']}",
        json={"end_date": "2026-12-27"},
        headers=headers,
    )
    assert invalid_range.status_code == 422
    assert invalid_range.json()["error"]["details"][0]["code"] == "invalid_date_range"

    cancelled = client.delete(
        f"{API}/care-profiles/{profile_id}/schedules/{second.json()['id']}",
        headers=headers,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled_at"] == "2026-12-28T10:00:00Z"
    cancelled_edit = client.patch(
        f"{API}/care-profiles/{profile_id}/schedules/{second.json()['id']}",
        json={"times": ["10:00"]},
        headers=headers,
    )
    assert cancelled_edit.status_code == 409
    assert cancelled_edit.json()["error"]["code"] == "schedule_cancelled"
    visible = client.get(f"{API}/care-profiles/{profile_id}/schedules", headers=headers)
    all_schedules = client.get(
        f"{API}/care-profiles/{profile_id}/schedules?include_cancelled=true",
        headers=headers,
    )
    assert visible.json()["meta"]["total"] == 1
    assert all_schedules.json()["meta"]["total"] == 2


def test_concurrent_schedule_create_serializes_on_profile_and_medication_lock(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    headers = bearer(token)
    medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "دارو"},
        headers=headers,
    ).json()
    activate_profile(database_url, profile_id)
    payload = ScheduleCreateRequest.model_validate(
        _schedule(times=["08:00"], weekdays=[1])
    )

    async def race() -> list[str]:
        engine = create_async_engine(database_url)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:

            async def create_one() -> str:
                async with session_factory() as session:
                    user = await session.scalar(
                        select(User).where(User.username == "sara")
                    )
                    assert user is not None
                    auth_session = await session.scalar(
                        select(AuthSession).where(AuthSession.user_id == user.id)
                    )
                    assert auth_session is not None
                    auth = AuthContext(
                        session=auth_session,
                        actor_type="companion",
                        user=user,
                        profile=None,
                        session_stage="full",
                    )
                    try:
                        await medications_service.create_schedule(
                            session,
                            profile_id=UUID(profile_id),
                            medication_id=UUID(medication["id"]),
                            payload=payload,
                            auth=auth,
                            now=clock.now,
                        )
                    except AppError as error:
                        return error.code
                    return "created"

            return await asyncio.gather(create_one(), create_one())
        finally:
            await engine.dispose()

    assert sorted(asyncio.run(race())) == ["created", "duplicate_schedule"]
    assert _count(database_url, "schedules") == 1


def test_active_elder_can_read_but_cannot_mutate_medications_or_schedules(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    profile_uuid = profile_id
    medication_id = insert_medication(database_url, profile_uuid)
    schedule_id = insert_schedule(database_url, medication_id)
    activate_profile(database_url, profile_id)
    _session_id, elder_token = insert_elder_session(database_url, profile_id)
    headers = bearer(elder_token)

    assert (
        client.get(
            f"{API}/care-profiles/{profile_id}/medications", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"{API}/care-profiles/{profile_id}/schedules", headers=headers
        ).status_code
        == 200
    )

    responses = (
        client.post(
            f"{API}/care-profiles/{profile_id}/medications",
            json={"name": "جدید"},
            headers=headers,
        ),
        client.patch(
            f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
            json={"name": "جدید"},
            headers=headers,
        ),
        client.delete(
            f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
            headers=headers,
        ),
        client.post(
            f"{API}/care-profiles/{profile_id}/medications/{medication_id}/schedules",
            json=_schedule(),
            headers=headers,
        ),
        client.patch(
            f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
            json={"times": ["10:00"]},
            headers=headers,
        ),
        client.delete(
            f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
            headers=headers,
        ),
    )
    assert [response.status_code for response in responses] == [403] * 6


def test_active_schedule_creation_catches_up_and_never_creates_past_doses(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    activate_profile(database_url, profile_id)
    headers = bearer(token)
    medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "دارو"},
        headers=headers,
    ).json()

    created = client.post(
        f"{API}/care-profiles/{profile_id}/medications/{medication['id']}/schedules",
        json=_schedule(times=["12:00"], weekdays=[1]),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    rows = fetch_rows(
        database_url,
        "SELECT scheduled_at, scheduled_local_date, status FROM dose_events "
        "WHERE medication_id = CAST(:medication_id AS uuid)",
        medication_id=medication["id"],
    )
    assert rows
    assert all(row["scheduled_at"] > clock.now for row in rows)
    assert all(row["scheduled_local_date"].isoformat() != TODAY for row in rows)
    assert any(
        row["scheduled_local_date"].isoformat()
        == (FIXED_NOW.date() + timedelta(days=7)).isoformat()
        for row in rows
    )
    watermark = fetch_rows(
        database_url,
        "SELECT dose_generated_through FROM care_profiles "
        "WHERE id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]["dose_generated_through"]
    assert watermark == clock.now


def test_schedule_occurrence_uses_profile_local_date_and_timezone(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token, timezone="Pacific/Kiritimati")
    activate_profile(database_url, profile_id)
    headers = bearer(token)
    medication = client.post(
        f"{API}/care-profiles/{profile_id}/medications",
        json={"name": "دارو"},
        headers=headers,
    ).json()

    created = client.post(
        f"{API}/care-profiles/{profile_id}/medications/{medication['id']}/schedules",
        json=_schedule(
            times=["00:30"],
            weekdays=[2],
            start_date="2026-12-29",
        ),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    event = fetch_rows(
        database_url,
        "SELECT scheduled_at, scheduled_local_date, scheduled_local_time "
        "FROM dose_events WHERE medication_id = CAST(:medication_id AS uuid)",
        medication_id=medication["id"],
    )[0]
    assert event["scheduled_at"] == FIXED_NOW + timedelta(minutes=30)
    assert event["scheduled_at"] > clock.now
    assert event["scheduled_local_date"].isoformat() == "2026-12-29"
    assert event["scheduled_local_time"].strftime("%H:%M") == "00:30"


def test_active_schedule_edit_catches_up_old_rules_and_rebuilds_future(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(
        database_url,
        profile_id,
        activated_at=FIXED_NOW - timedelta(days=2),
        dose_generated_through=FIXED_NOW - timedelta(days=2),
    )
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        start_date=FIXED_NOW.date() - timedelta(days=2),
    )
    old_future_event = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW + timedelta(hours=1),
    )

    updated = client.patch(
        f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
        json={"times": ["15:00"]},
        headers=bearer(token),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["times"] == ["15:00"]
    events = fetch_rows(
        database_url,
        "SELECT id, scheduled_local_date, scheduled_local_time, status, scheduled_at "
        "FROM dose_events WHERE medication_id = CAST(:medication_id AS uuid)",
        medication_id=medication_id,
    )
    by_id = {str(row["id"]): row for row in events}
    assert by_id[str(old_future_event)]["status"] == "cancelled"
    missed_today = [
        row
        for row in events
        if row["scheduled_local_date"] == FIXED_NOW.date()
        and row["scheduled_local_time"].strftime("%H:%M") == "12:00"
    ]
    assert len(missed_today) == 1
    assert missed_today[0]["status"] == "unknown"
    new_today = [
        row
        for row in events
        if row["scheduled_local_date"] == FIXED_NOW.date()
        and row["scheduled_local_time"].strftime("%H:%M") == "15:00"
    ]
    assert len(new_today) == 1
    assert new_today[0]["status"] == "scheduled"
    assert new_today[0]["scheduled_at"] > clock.now
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'schedule.updated' AND target_id = CAST(:target_id AS uuid)",
            target_id=schedule_id,
        )
        == 1
    )
    cancelled = client.delete(
        f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
        headers=bearer(token),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled_at"] == "2026-12-28T10:00:00Z"
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'schedule.cancelled' AND target_id = CAST(:target_id AS uuid)",
            target_id=schedule_id,
        )
        == 1
    )


def test_schedule_edit_same_day_warning_and_acknowledgment(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(database_url, profile_id)
    schedule_id = insert_schedule(database_url, medication_id, times=["08:00"])
    confirmed_at = FIXED_NOW - timedelta(minutes=30)
    insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW - timedelta(hours=5, minutes=30),
        status="confirmed",
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=confirmed_at,
    )
    path = f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}"

    warned = client.patch(path, json={"times": ["14:00"]}, headers=bearer(token))
    assert warned.status_code == 409, warned.text
    assert warned.json()["error"]["code"] == "duplicate_today_warning"
    assert warned.json()["error"]["details"]["medications"][0]["medication_id"] == str(
        medication_id
    )
    assert (
        _count(database_url, "schedules", "id = CAST(:id AS uuid)", id=schedule_id) == 1
    )
    assert fetch_rows(
        database_url,
        "SELECT times FROM schedules WHERE id = CAST(:id AS uuid)",
        id=schedule_id,
    )[0]["times"] == ["08:00"]

    accepted = client.patch(
        path,
        json={"times": ["14:00"], "confirm_duplicate_today": True},
        headers=bearer(token),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["times"] == ["14:00"]
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'schedule.updated' AND target_id = CAST(:target_id AS uuid) "
            "AND meta @> '{\"duplicate_today_acknowledged\": true}'::jsonb",
            target_id=schedule_id,
        )
        == 1
    )
    assert (
        _count(
            database_url,
            "dose_events",
            "medication_id = CAST(:medication_id AS uuid) AND status = 'scheduled' "
            "AND scheduled_local_date = :today AND scheduled_at > :now",
            medication_id=medication_id,
            today=FIXED_NOW.date(),
            now=clock.now,
        )
        >= 1
    )


def test_active_schedule_delete_catches_up_before_cancellation(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(
        database_url,
        profile_id,
        activated_at=FIXED_NOW - timedelta(days=1),
        dose_generated_through=FIXED_NOW - timedelta(days=1),
    )
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        start_date=FIXED_NOW.date() - timedelta(days=1),
    )
    future_event = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW + timedelta(hours=1),
    )

    cancelled = client.delete(
        f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
        headers=bearer(token),
    )
    assert cancelled.status_code == 200, cancelled.text
    rows = fetch_rows(
        database_url,
        "SELECT id, scheduled_local_date, status FROM dose_events "
        "WHERE medication_id = CAST(:medication_id AS uuid)",
        medication_id=medication_id,
    )
    statuses = {str(row["id"]): row["status"] for row in rows}
    assert statuses[str(future_event)] == "cancelled"
    assert any(
        row["scheduled_local_date"] == FIXED_NOW.date() and row["status"] == "unknown"
        for row in rows
    )
    watermark = fetch_rows(
        database_url,
        "SELECT dose_generated_through FROM care_profiles "
        "WHERE id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]["dose_generated_through"]
    assert watermark == clock.now
    repeated = client.delete(
        f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}",
        headers=bearer(token),
    )
    assert repeated.status_code == 200
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'schedule.cancelled' AND target_id = CAST(:target_id AS uuid)",
            target_id=schedule_id,
        )
        == 1
    )


def test_archive_catches_up_old_schedule_and_cancels_only_future_events(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id, compartment_number=2)
    activate_profile(
        database_url,
        profile_id,
        activated_at=FIXED_NOW - timedelta(days=2),
        dose_generated_through=FIXED_NOW - timedelta(days=2),
    )
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        start_date=FIXED_NOW.date() - timedelta(days=2),
    )
    past_confirmed = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW - timedelta(hours=4),
        status="confirmed",
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=FIXED_NOW - timedelta(hours=3),
    )
    future_scheduled = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW + timedelta(hours=1),
    )

    archived = client.delete(
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}",
        headers=bearer(token),
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["compartment_number"] is None
    box = fetch_rows(
        database_url,
        "SELECT layout_ack_required, layout_changed_at, layout_acknowledged_at "
        "FROM pill_boxes WHERE care_profile_id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]
    assert box["layout_ack_required"] is True
    assert box["layout_changed_at"] == FIXED_NOW
    assert box["layout_acknowledged_at"] is None
    events = fetch_rows(
        database_url,
        "SELECT id, scheduled_local_date, status FROM dose_events "
        "WHERE medication_id = CAST(:medication_id AS uuid)",
        medication_id=medication_id,
    )
    statuses = {str(row["id"]): row["status"] for row in events}
    assert statuses[str(past_confirmed)] == "confirmed"
    assert statuses[str(future_scheduled)] == "cancelled"
    missed = [
        row
        for row in events
        if row["status"] == "unknown"
        and row["scheduled_local_date"]
        in (
            FIXED_NOW.date() - timedelta(days=1),
            FIXED_NOW.date(),
        )
    ]
    assert len(missed) == 2
    assert all(row["status"] == "unknown" for row in missed)
    assert (
        _count(
            database_url,
            "schedules",
            "medication_id = CAST(:medication_id AS uuid) AND cancelled_at IS NOT NULL",
            medication_id=medication_id,
        )
        == 1
    )
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'pill_box.layout_changed' AND care_profile_id = "
            "CAST(:profile_id AS uuid)",
            profile_id=profile_id,
        )
        == 1
    )


def test_duplicate_today_warning_rolls_back_catchup_and_audits_confirmation(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    activate_profile(
        database_url,
        profile_id,
        activated_at=FIXED_NOW - timedelta(days=1),
        dose_generated_through=FIXED_NOW - timedelta(days=1),
    )
    schedule_id = insert_schedule(database_url, medication_id, times=["08:00"])
    confirmed_at = FIXED_NOW - timedelta(minutes=30)
    insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=FIXED_NOW - timedelta(hours=5, minutes=30),
        status="confirmed",
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=confirmed_at,
    )
    headers = bearer(token)
    schedule_path = (
        f"{API}/care-profiles/{profile_id}/medications/{medication_id}/schedules"
    )
    payload = _schedule(times=["14:00"], weekdays=[1])

    warned = client.post(schedule_path, json=payload, headers=headers)
    assert warned.status_code == 409, warned.text
    assert warned.json()["error"]["code"] == "duplicate_today_warning"
    assert warned.json()["error"]["details"]["medications"] == [
        {
            "medication_id": str(medication_id),
            "medication_name": "قرص فشار",
            "confirmed_times": [confirmed_at.isoformat().replace("+00:00", "Z")],
        }
    ]
    assert _count(database_url, "schedules") == 1
    assert _count(database_url, "dose_events") == 1
    watermark = fetch_rows(
        database_url,
        "SELECT dose_generated_through FROM care_profiles "
        "WHERE id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]["dose_generated_through"]
    assert watermark == FIXED_NOW - timedelta(days=1)

    accepted = client.post(
        schedule_path,
        json={**payload, "confirm_duplicate_today": True},
        headers=headers,
    )
    assert accepted.status_code == 201, accepted.text
    assert _count(database_url, "schedules") == 2
    assert (
        _count(
            database_url,
            "audit_logs",
            "action = 'schedule.created' AND target_id = CAST(:target_id AS uuid) "
            "AND meta @> '{\"duplicate_today_acknowledged\": true}'::jsonb",
            target_id=accepted.json()["id"],
        )
        == 1
    )
    added_today = fetch_rows(
        database_url,
        "SELECT scheduled_at FROM dose_events "
        "WHERE medication_id = CAST(:medication_id AS uuid) "
        "AND scheduled_local_date = :today AND status = 'scheduled' "
        "AND scheduled_at > :now",
        medication_id=medication_id,
        today=FIXED_NOW.date(),
        now=clock.now,
    )
    assert [row["scheduled_at"] for row in added_today] == [
        FIXED_NOW.replace(hour=10, minute=30)
    ]
    no_new_occurrence = client.post(
        schedule_path,
        json=_schedule(times=["09:00"], weekdays=[1]),
        headers=headers,
    )
    assert no_new_occurrence.status_code == 201, no_new_occurrence.text
    assert (
        fetch_rows(
            database_url,
            "SELECT meta FROM audit_logs WHERE action = 'schedule.created' "
            "AND target_id = CAST(:target_id AS uuid)",
            target_id=no_new_occurrence.json()["id"],
        )[0]["meta"]
        == {}
    )
