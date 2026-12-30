from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_now
from app.core.config import get_settings
from app.core.security import create_access_token
from app.core.timezones import late_until_utc
from app.main import app
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    FakeClock,
    activate_profile,
    bearer,
    execute_write,
    fetch_rows,
    insert_dose,
    insert_elder_session,
    insert_medication,
    insert_schedule,
    register_companion,
)

API = "/api/v1"
ALL_WEEKDAYS = [1, 2, 3, 4, 5, 6, 7]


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


def _active_context(
    client: TestClient,
    database_url: str,
    *,
    now: datetime = FIXED_NOW,
    timezone: str = "Asia/Tehran",
) -> tuple[str, str, str, str, str]:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token, timezone=timezone)
    tz = ZoneInfo(timezone)
    local_today = now.astimezone(tz).date()
    medication_id = insert_medication(database_url, profile_id, compartment_number=2)
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["15:00"],
        weekdays=ALL_WEEKDAYS,
        start_date=local_today + timedelta(days=8),
    )
    activate_profile(
        database_url,
        profile_id,
        activated_at=now,
        dose_generated_through=now,
    )
    _session_id, elder_token = insert_elder_session(database_url, profile_id, now=now)
    return (
        companion_token,
        profile_id,
        str(medication_id),
        str(schedule_id),
        elder_token,
    )


def _insert_event(
    database_url: str,
    *,
    profile_id: str,
    medication_id: str,
    schedule_id: str,
    scheduled_at: datetime,
    timezone: str = "Asia/Tehran",
    status: str = "scheduled",
    window_minutes: int = 60,
    snooze_minutes: int = 15,
    deadline_at: datetime | None = None,
    late_until_at: datetime | None = None,
    confirmation_timing: str | None = None,
    pre_confirm_status: str | None = None,
    confirmed_at: datetime | None = None,
    first_presented_at: datetime | None = None,
    snooze_count: int = 0,
    snoozed_until: datetime | None = None,
) -> str:
    tz = ZoneInfo(timezone)
    local = scheduled_at.astimezone(tz)
    deadline = deadline_at or scheduled_at + timedelta(minutes=window_minutes)
    late_until = late_until_at or late_until_utc(deadline, tz)
    dose_id = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=scheduled_at,
        local_date=local.date(),
        local_time=local.time().replace(tzinfo=None),
        status=status,
        window_minutes=window_minutes,
        snooze_minutes=snooze_minutes,
        deadline_at=deadline,
        late_until_at=late_until,
        confirmation_timing=confirmation_timing,
        pre_confirm_status=pre_confirm_status,
        confirmed_at=confirmed_at,
    )
    if first_presented_at is not None or snooze_count or snoozed_until is not None:
        execute_write(
            database_url,
            "UPDATE dose_events SET first_presented_at = :presented, "
            "snooze_count = :snooze_count, snoozed_until = :snoozed_until "
            "WHERE id = CAST(:dose_id AS uuid)",
            presented=first_presented_at,
            snooze_count=snooze_count,
            snoozed_until=snoozed_until,
            dose_id=str(dose_id),
        )
    return str(dose_id)


def _path(dose_id: str, action: str) -> str:
    return f"{API}/elder/doses/{dose_id}/{action}"


def _elder_token_at(database_url: str, profile_id: str, now: datetime) -> str:
    session_id = fetch_rows(
        database_url,
        "SELECT id FROM auth_sessions WHERE care_profile_id = "
        "CAST(:profile_id AS uuid) AND actor_type = 'elder'",
        profile_id=profile_id,
    )[0]["id"]
    return create_access_token(
        session_id=session_id,
        actor_type="elder",
        now=now,
        ttl_seconds=900,
        secret_key=get_settings().secret_key,
    )


def _event(database_url: str, dose_id: str) -> dict[str, Any]:
    return fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE id = CAST(:dose_id AS uuid)",
        dose_id=dose_id,
    )[0]


def test_generation_catches_up_beyond_horizon_and_is_idempotent(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    medication_id = insert_medication(database_url, profile_id)
    watermark = clock.now - timedelta(days=10)
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        weekdays=ALL_WEEKDAYS,
        start_date=clock.now.date() - timedelta(days=9),
    )
    preexisting_at = datetime(2026, 12, 20, 8, 30, tzinfo=UTC)
    preexisting_occurrence = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=str(medication_id),
        schedule_id=str(schedule_id),
        scheduled_at=preexisting_at,
    )
    activate_profile(
        database_url,
        profile_id,
        activated_at=watermark,
        dose_generated_through=watermark,
    )

    generated = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
    assert generated.status_code == 200, generated.text
    rows = fetch_rows(
        database_url,
        "SELECT status, scheduled_at, first_presented_at, snooze_count "
        "FROM dose_events WHERE schedule_id = CAST(:schedule_id AS uuid)",
        schedule_id=schedule_id,
    )
    missed = [row for row in rows if row["scheduled_at"] <= clock.now]
    future = [row for row in rows if row["scheduled_at"] > clock.now]
    assert len(missed) == 10
    assert all(
        row["status"] == "unknown"
        for row in missed
        if row["scheduled_at"] != preexisting_at
    )
    assert _event(database_url, preexisting_occurrence)["status"] == "scheduled"
    assert all(row["first_presented_at"] is None for row in missed)
    assert all(row["snooze_count"] == 0 for row in missed)
    assert len(future) == 7
    assert all(row["status"] == "scheduled" for row in future)
    assert (
        fetch_rows(
            database_url,
            "SELECT dose_generated_through FROM care_profiles "
            "WHERE id = CAST(:profile_id AS uuid)",
            profile_id=profile_id,
        )[0]["dose_generated_through"]
        == clock.now
    )

    repeated = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
    assert repeated.status_code == 200
    assert (
        len(
            fetch_rows(
                database_url,
                "SELECT id FROM dose_events WHERE schedule_id = "
                "CAST(:schedule_id AS uuid)",
                schedule_id=schedule_id,
            )
        )
        == 17
    )


def test_generation_watermark_does_not_move_backwards(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token)
    medication_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url,
        medication_id,
        start_date=clock.now.date() + timedelta(days=8),
    )
    activate_profile(
        database_url,
        profile_id,
        activated_at=clock.now - timedelta(days=1),
        dose_generated_through=clock.now - timedelta(days=1),
    )
    path = f"{API}/care-profiles/{profile_id}"

    forward = client.get(path, headers=bearer(companion_token))
    assert forward.status_code == 200
    clock.advance(days=-1)
    backward = client.get(path, headers=bearer(companion_token))
    assert backward.status_code == 200

    watermark = fetch_rows(
        database_url,
        "SELECT dose_generated_through FROM care_profiles "
        "WHERE id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]["dose_generated_through"]
    assert watermark == FIXED_NOW


def test_concurrent_generation_keeps_single_event_per_occurrence(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token)
    medication_id = insert_medication(database_url, profile_id)
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        weekdays=ALL_WEEKDAYS,
        start_date=clock.now.date() - timedelta(days=1),
    )
    activate_profile(
        database_url,
        profile_id,
        activated_at=clock.now - timedelta(days=2),
        dose_generated_through=clock.now - timedelta(days=2),
    )
    path = f"{API}/care-profiles/{profile_id}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _index: client.get(path, headers=bearer(companion_token)),
                range(2),
            )
        )

    assert [response.status_code for response in responses] == [200, 200]
    rows = fetch_rows(
        database_url,
        "SELECT scheduled_at, status FROM dose_events "
        "WHERE schedule_id = CAST(:schedule_id AS uuid)",
        schedule_id=schedule_id,
    )
    assert len(rows) == 9
    assert len({row["scheduled_at"] for row in rows}) == 9
    assert sum(row["status"] == "unknown" for row in rows) == 2
    assert sum(row["status"] == "scheduled" for row in rows) == 7


def test_concurrent_generation_and_schedule_edit_keep_old_and_new_rules_separate(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token)
    medication_id = insert_medication(database_url, profile_id)
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["12:00"],
        weekdays=ALL_WEEKDAYS,
        start_date=clock.now.date() - timedelta(days=9),
    )
    watermark = clock.now - timedelta(days=10)
    activate_profile(
        database_url,
        profile_id,
        activated_at=watermark,
        dose_generated_through=watermark,
    )
    profile_path = f"{API}/care-profiles/{profile_id}"
    edit_path = f"{API}/care-profiles/{profile_id}/schedules/{schedule_id}"

    def run_generation(_index: int):
        return client.get(profile_path, headers=bearer(companion_token))

    def edit_schedule(_index: int):
        return client.patch(
            edit_path,
            json={"times": ["15:00"]},
            headers=bearer(companion_token),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        generation_future = pool.submit(run_generation, 0)
        edit_future = pool.submit(edit_schedule, 0)
        results = [generation_future.result(), edit_future.result()]
    assert [response.status_code for response in results] == [200, 200]

    events = fetch_rows(
        database_url,
        "SELECT scheduled_at, scheduled_local_time, status FROM dose_events "
        "WHERE schedule_id = CAST(:schedule_id AS uuid)",
        schedule_id=schedule_id,
    )
    assert all(
        row["scheduled_at"] > clock.now or row["status"] != "scheduled"
        for row in events
    )
    assert all(
        row["scheduled_local_time"].strftime("%H:%M") == "15:00"
        for row in events
        if row["status"] == "scheduled"
    )
    assert any(
        row["scheduled_local_time"].strftime("%H:%M") == "12:00"
        and row["status"] == "unknown"
        for row in events
    )
    assert (
        fetch_rows(
            database_url,
            "SELECT dose_generated_through FROM care_profiles "
            "WHERE id = CAST(:profile_id AS uuid)",
            profile_id=profile_id,
        )[0]["dose_generated_through"]
        == clock.now
    )


def test_present_snooze_repeat_and_confirm_while_snoozed(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=10),
    )
    headers = bearer(elder_token)

    present = client.post(_path(dose_id, "present"), headers=headers)
    assert present.status_code == 200, present.text
    assert present.json()["first_presented_at"] == "2026-12-28T10:00:00Z"
    assert present.json()["can_confirm"] is True
    assert present.json()["can_snooze"] is True
    repeated_present = client.post(_path(dose_id, "present"), headers=headers)
    assert repeated_present.status_code == 200
    assert (
        repeated_present.json()["first_presented_at"]
        == present.json()["first_presented_at"]
    )

    snoozed = client.post(_path(dose_id, "snooze"), headers=headers)
    assert snoozed.status_code == 200, snoozed.text
    assert snoozed.json()["snooze_count"] == 1
    assert snoozed.json()["snoozed_until"] == "2026-12-28T10:15:00Z"
    assert snoozed.json()["can_snooze"] is False
    assert snoozed.json()["can_confirm"] is True
    assert (
        client.post(_path(dose_id, "present"), headers=headers).json()["error"]["code"]
        == "dose_snoozed"
    )
    repeated_snooze = client.post(_path(dose_id, "snooze"), headers=headers)
    assert repeated_snooze.status_code == 409
    assert repeated_snooze.json()["error"]["code"] == "snooze_already_used"

    confirmed_while_snoozed = client.post(_path(dose_id, "confirm"), headers=headers)
    assert confirmed_while_snoozed.status_code == 200
    assert confirmed_while_snoozed.json()["confirmation_timing"] == "on_time"
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs WHERE action = 'dose.snoozed'",
        )[0]["total"]
        == 1
    )


def test_custom_snooze_becomes_presentable_at_snoozed_until(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=10),
        snooze_minutes=5,
    )
    headers = bearer(elder_token)

    snoozed = client.post(_path(dose_id, "snooze"), headers=headers)
    assert snoozed.status_code == 200
    assert snoozed.json()["snoozed_until"] == "2026-12-28T10:05:00Z"

    clock.advance(minutes=5)
    presented = client.post(_path(dose_id, "present"), headers=headers)
    assert presented.status_code == 200, presented.text
    assert presented.json()["first_presented_at"] == "2026-12-28T10:05:00Z"


def test_present_and_snooze_enforce_due_deadline_and_snooze_too_late(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    headers = bearer(elder_token)
    future_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now + timedelta(seconds=1),
    )
    for action in ("present", "snooze"):
        response = client.post(_path(future_id, action), headers=headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "dose_not_due"
    future_confirm = client.post(_path(future_id, "confirm"), headers=headers)
    assert future_confirm.status_code == 409
    assert future_confirm.json()["error"]["code"] == "dose_not_due"

    short_window_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=10),
        deadline_at=clock.now + timedelta(minutes=10),
        window_minutes=20,
    )
    too_late = client.post(_path(short_window_id, "snooze"), headers=headers)
    assert too_late.status_code == 409
    assert too_late.json()["error"]["code"] == "snooze_too_late"

    exact_boundary_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=11),
        deadline_at=clock.now + timedelta(minutes=15),
        window_minutes=25,
    )
    exact_too_late = client.post(_path(exact_boundary_id, "snooze"), headers=headers)
    assert exact_too_late.status_code == 409
    assert exact_too_late.json()["error"]["code"] == "snooze_too_late"

    expired_present = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=60),
        deadline_at=clock.now,
    )
    deadline_response = client.post(_path(expired_present, "present"), headers=headers)
    assert deadline_response.status_code == 409
    assert deadline_response.json()["error"]["code"] == "deadline_passed"
    assert _event(database_url, expired_present)["status"] == "unknown"

    cancelled_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=5),
        status="cancelled",
    )
    cancelled_confirm = client.post(_path(cancelled_id, "confirm"), headers=headers)
    assert cancelled_confirm.status_code == 409
    assert cancelled_confirm.json()["error"]["code"] == "dose_cancelled"


def test_confirm_exact_scheduled_and_deadline_boundaries_and_idempotency(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    headers = bearer(elder_token)
    exactly_due = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now,
    )

    confirmed = client.post(_path(exactly_due, "confirm"), headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    assert confirmed.json()["confirmation_timing"] == "on_time"
    assert confirmed.json()["can_undo_confirm"] is True
    assert confirmed.json()["undo_until"] == "2026-12-28T10:02:00Z"
    assert confirmed.json()["confirmed_times_today"] == ["2026-12-28T10:00:00Z"]

    cutoff = late_until_utc(clock.now + timedelta(minutes=60), ZoneInfo("Asia/Tehran"))
    clock.now = cutoff + timedelta(seconds=1)
    headers = bearer(_elder_token_at(database_url, profile_id, clock.now))
    repeated = client.post(_path(exactly_due, "confirm"), headers=headers)
    assert repeated.status_code == 200
    assert repeated.json()["confirmed_at"] == "2026-12-28T10:00:00Z"
    assert repeated.json()["can_undo_confirm"] is False
    assert repeated.json()["undo_until"] == "2026-12-28T10:02:00Z"
    audit = fetch_rows(
        database_url,
        "SELECT meta FROM audit_logs WHERE action = 'dose.confirmed'",
    )[0]["meta"]
    assert audit == {"confirmation_timing": "on_time"}


def test_confirmed_times_today_filters_other_medicines_and_scheduled_days(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    earlier = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=20),
        status="confirmed",
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=clock.now - timedelta(minutes=10),
    )
    other_day = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(days=1, hours=1),
        status="confirmed",
        confirmation_timing="late",
        pre_confirm_status="unknown",
        confirmed_at=clock.now - timedelta(days=1),
    )
    other_medication_id = str(insert_medication(database_url, profile_id))
    other_schedule_id = str(
        insert_schedule(
            database_url,
            other_medication_id,
            start_date=clock.now.date() + timedelta(days=8),
        )
    )
    other_medication = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=other_medication_id,
        schedule_id=other_schedule_id,
        scheduled_at=clock.now - timedelta(minutes=15),
        status="confirmed",
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=clock.now - timedelta(minutes=5),
    )
    assert _event(database_url, earlier)["status"] == "confirmed"
    assert _event(database_url, other_day)["status"] == "confirmed"
    assert _event(database_url, other_medication)["status"] == "confirmed"
    target_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now,
    )

    confirmed = client.post(_path(target_id, "confirm"), headers=bearer(elder_token))

    assert confirmed.status_code == 200
    assert confirmed.json()["confirmed_times_today"] == [
        "2026-12-28T09:50:00Z",
        "2026-12-28T10:00:00Z",
    ]


def test_generated_unknown_is_on_time_and_late_cutoff_is_inclusive(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token)
    medication_id = insert_medication(database_url, profile_id)
    timezone = ZoneInfo("Asia/Tehran")
    local_today = clock.now.astimezone(timezone).date()
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=["13:25"],
        weekdays=ALL_WEEKDAYS,
        start_date=local_today,
    )
    watermark = clock.now - timedelta(minutes=10)
    activate_profile(
        database_url,
        profile_id,
        activated_at=watermark,
        dose_generated_through=watermark,
    )
    _, elder_token = insert_elder_session(database_url, profile_id, now=clock.now)
    generated = client.get(
        f"{API}/care-profiles/{profile_id}",
        headers=bearer(companion_token),
    )
    assert generated.status_code == 200
    catchup = fetch_rows(
        database_url,
        "SELECT id, status, deadline_at FROM dose_events "
        "WHERE schedule_id = CAST(:schedule_id AS uuid) "
        "AND scheduled_at = :scheduled_at",
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=5),
    )[0]
    assert catchup["status"] == "unknown"
    assert catchup["deadline_at"] > clock.now
    before_deadline = client.post(
        _path(str(catchup["id"]), "confirm"), headers=bearer(elder_token)
    )
    assert before_deadline.status_code == 200
    assert before_deadline.json()["confirmation_timing"] == "on_time"

    cutoff = late_until_utc(clock.now, timezone)
    late_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(hours=2),
        status="unknown",
        deadline_at=clock.now - timedelta(hours=1),
        late_until_at=cutoff,
    )
    clock.now = cutoff
    late_token = _elder_token_at(database_url, profile_id, cutoff)
    headers = bearer(late_token)
    late = client.post(_path(late_id, "confirm"), headers=headers)
    assert late.status_code == 200
    assert late.json()["confirmation_timing"] == "late"
    assert late.json()["can_undo_confirm"] is True
    assert late.json()["confirmed_times_today"] == [
        "2026-12-28T10:00:00Z",
        cutoff.isoformat().replace("+00:00", "Z"),
    ]

    after_cutoff_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=cutoff - timedelta(hours=2),
        status="unknown",
        deadline_at=cutoff - timedelta(hours=1),
        late_until_at=cutoff,
    )
    clock.advance(seconds=1)
    closed = client.post(_path(after_cutoff_id, "confirm"), headers=headers)
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "late_window_closed"


def test_late_cutoff_uses_deadline_local_date_for_2330_and_0010_doses(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, _elder_token = _active_context(
        client, database_url
    )
    tz = ZoneInfo("Asia/Tehran")
    cutoff = datetime(2026, 12, 29, 20, 29, 59, tzinfo=UTC)
    dose_2330_at = datetime(2026, 12, 28, 20, 0, tzinfo=UTC)
    dose_0010_at = datetime(2026, 12, 28, 20, 40, tzinfo=UTC)
    dose_2330 = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=dose_2330_at,
        window_minutes=60,
    )
    dose_0010 = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=dose_0010_at,
        window_minutes=60,
    )
    assert _event(database_url, dose_2330)["late_until_at"] == late_until_utc(
        dose_2330_at + timedelta(minutes=60), tz
    )
    assert _event(database_url, dose_0010)["late_until_at"] == cutoff

    deadline_2330 = dose_2330_at + timedelta(minutes=60)
    clock.now = deadline_2330
    headers = bearer(_elder_token_at(database_url, profile_id, clock.now))
    confirmed_2330 = client.post(_path(dose_2330, "confirm"), headers=headers)
    assert confirmed_2330.status_code == 200
    assert confirmed_2330.json()["confirmation_timing"] == "late"

    clock.now = cutoff
    headers = bearer(_elder_token_at(database_url, profile_id, clock.now))
    confirmed_0010 = client.post(_path(dose_0010, "confirm"), headers=headers)
    assert confirmed_0010.status_code == 200
    assert confirmed_0010.json()["confirmation_timing"] == "late"
    assert confirmed_0010.json()["confirmed_times_today"] == ["2026-12-29T20:29:59Z"]


@pytest.mark.parametrize(
    ("presented", "expected_pre_confirm"),
    [(True, "unconfirmed"), (False, "unknown")],
)
def test_exact_deadline_resolves_before_late_confirmation(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    presented: bool,
    expected_pre_confirm: str,
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    deadline = clock.now
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=deadline - timedelta(minutes=60),
        deadline_at=deadline,
        late_until_at=late_until_utc(deadline, ZoneInfo("Asia/Tehran")),
        first_presented_at=deadline - timedelta(minutes=30) if presented else None,
    )

    confirmed = client.post(_path(dose_id, "confirm"), headers=bearer(elder_token))

    assert confirmed.status_code == 200
    assert confirmed.json()["confirmation_timing"] == "late"
    assert _event(database_url, dose_id)["pre_confirm_status"] == (expected_pre_confirm)


def test_undo_restores_state_and_inclusive_two_minute_window(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    headers = bearer(elder_token)
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=1),
    )
    confirmed = client.post(_path(dose_id, "confirm"), headers=headers)
    assert confirmed.status_code == 200
    clock.advance(minutes=2)

    undone = client.post(_path(dose_id, "undo-confirm"), headers=headers)
    assert undone.status_code == 200, undone.text
    assert undone.json()["status"] == "scheduled"
    assert undone.json()["confirmation_timing"] is None
    assert undone.json()["confirmed_at"] is None
    assert undone.json()["can_undo_confirm"] is False
    assert undone.json()["undo_until"] is None
    assert _event(database_url, dose_id)["pre_confirm_status"] is None

    not_confirmed = client.post(_path(dose_id, "undo-confirm"), headers=headers)
    assert not_confirmed.status_code == 409
    assert not_confirmed.json()["error"]["code"] == "dose_not_confirmed"

    reconfirmed = client.post(_path(dose_id, "confirm"), headers=headers)
    assert reconfirmed.status_code == 200
    clock.advance(seconds=121)
    expired_undo = client.post(_path(dose_id, "undo-confirm"), headers=headers)
    assert expired_undo.status_code == 409
    assert expired_undo.json()["error"]["code"] == "undo_window_closed"
    audit = fetch_rows(
        database_url,
        "SELECT meta FROM audit_logs WHERE action = 'dose.confirm_undone'",
    )[0]["meta"]
    assert audit == {
        "confirmation_timing": "on_time",
        "restored_status": "scheduled",
    }


@pytest.mark.parametrize("previous_status", ["unconfirmed", "unknown"])
def test_undo_restores_late_confirmation_and_keeps_presentation_snooze_data(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    previous_status: str,
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    presented_at = clock.now - timedelta(minutes=50)
    snoozed_until = clock.now - timedelta(minutes=35)
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(hours=2),
        status=previous_status,
        deadline_at=clock.now - timedelta(hours=1),
        first_presented_at=presented_at,
        snooze_count=1,
        snoozed_until=snoozed_until,
    )

    confirmed = client.post(_path(dose_id, "confirm"), headers=bearer(elder_token))
    assert confirmed.status_code == 200
    assert confirmed.json()["confirmation_timing"] == "late"
    clock.advance(minutes=2)
    undone = client.post(_path(dose_id, "undo-confirm"), headers=bearer(elder_token))

    assert undone.status_code == 200
    assert undone.json()["status"] == previous_status
    assert undone.json()["can_confirm_late"] is True
    assert undone.json()["first_presented_at"] == "2026-12-28T09:10:00Z"
    assert undone.json()["snooze_count"] == 1
    assert undone.json()["snoozed_until"] == "2026-12-28T09:25:00Z"
    assert undone.json()["confirmation_timing"] is None
    assert undone.json()["confirmed_at"] is None
    audit = fetch_rows(
        database_url,
        "SELECT meta FROM audit_logs WHERE action = 'dose.confirm_undone'",
    )[0]["meta"]
    assert audit == {
        "confirmation_timing": "late",
        "restored_status": previous_status,
    }


@pytest.mark.parametrize(
    ("presented", "expected_status"),
    [(True, "unconfirmed"), (False, "unknown")],
)
def test_undo_after_deadline_resolves_restored_scheduled_state(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    presented: bool,
    expected_status: str,
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    headers = bearer(elder_token)
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=14),
        window_minutes=15,
        first_presented_at=clock.now - timedelta(minutes=10) if presented else None,
    )
    confirmed = client.post(_path(dose_id, "confirm"), headers=headers)
    assert confirmed.status_code == 200
    assert confirmed.json()["confirmation_timing"] == "on_time"
    clock.advance(minutes=2)

    undone = client.post(_path(dose_id, "undo-confirm"), headers=headers)
    assert undone.status_code == 200
    assert undone.json()["status"] == expected_status
    assert undone.json()["can_confirm_late"] is True


def test_actions_restrict_companions_and_hide_other_profiles_doses(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token, profile_id, medication_id, schedule_id, elder_token = (
        _active_context(client, database_url)
    )
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=5),
    )
    for action in ("present", "snooze", "confirm", "undo-confirm"):
        denied = client.post(_path(dose_id, action), headers=bearer(companion_token))
        assert denied.status_code == 403

    other_profile_id = _create_profile(client, companion_token)
    other_medication_id = insert_medication(database_url, other_profile_id)
    _other_schedule_id = insert_schedule(database_url, other_medication_id)
    activate_profile(database_url, other_profile_id)
    _, other_elder_token = insert_elder_session(
        database_url, other_profile_id, now=clock.now
    )
    hidden = client.post(_path(dose_id, "confirm"), headers=bearer(other_elder_token))
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "dose_not_found"


def test_concurrent_confirm_is_idempotent_and_concurrent_undo_has_one_winner(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _active_context(
        client, database_url
    )
    dose_id = _insert_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=clock.now - timedelta(minutes=1),
    )
    headers = bearer(elder_token)

    def request(action: str):
        return client.post(_path(dose_id, action), headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        confirmed = list(pool.map(lambda _index: request("confirm"), range(2)))
    assert [response.status_code for response in confirmed] == [200, 200]
    assert (
        fetch_rows(
            database_url,
            "SELECT count(*) AS total FROM audit_logs WHERE action = 'dose.confirmed'",
        )[0]["total"]
        == 1
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        undone = list(pool.map(lambda _index: request("undo-confirm"), range(2)))
    assert sorted(response.status_code for response in undone) == [200, 409]
    errors = [
        response.json()["error"]["code"]
        for response in undone
        if response.status_code == 409
    ]
    assert errors == ["dose_not_confirmed"]
