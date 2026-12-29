import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1.deps import get_now
from app.core.config import get_settings
from app.core.security import create_access_token
from app.main import app
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.tests.integration.care_profile_test_utils import (
    FIXED_NOW,
    PASSWORD,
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
    revoke_link,
)

API = "/api/v1"


@pytest.fixture()
def clock() -> Iterator[FakeClock]:
    fake = FakeClock()
    app.dependency_overrides[get_now] = lambda: fake.now
    yield fake
    app.dependency_overrides.pop(get_now, None)


def _register(
    client: TestClient, *, username: str = "sara", display_name: str = "سارا"
) -> tuple[str, dict[str, Any]]:
    response = register_companion(client, username=username, display_name=display_name)
    assert response.status_code == 201, response.text
    client.cookies.clear()
    body = response.json()
    return body["access_token"], body["user"]


def _login(client: TestClient, username: str = "sara") -> str:
    response = client.post(
        f"{API}/auth/companion/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    client.cookies.clear()
    return response.json()["access_token"]


def _create_profile(client: TestClient, token: str, **overrides: Any) -> dict[str, Any]:
    payload = {"elder_display_name": "مادر", **overrides}
    response = client.post(f"{API}/care-profiles", json=payload, headers=bearer(token))
    assert response.status_code == 201, response.text
    return response.json()


def _count(database_url: str, table: str, where: str = "", **params: Any) -> int:
    sql = f"SELECT COUNT(*) AS n FROM {table}"
    if where:
        sql += f" WHERE {where}"
    return int(fetch_rows(database_url, sql, **params)[0]["n"])


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def test_create_draft_response_persistence_and_audit(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, user = _register(client)

    response = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": "  مادر  "},
        headers=bearer(token),
    )

    assert response.status_code == 201
    body = response.json()
    profile = body["profile"]
    profile_id = profile["id"]
    assert profile == {
        "id": profile_id,
        "elder_display_name": "مادر",
        "timezone": "Asia/Tehran",
        "dose_window_minutes": 60,
        "snooze_minutes": 15,
        "status": "pending_activation",
        "setup_expires_at": _iso(FIXED_NOW + timedelta(hours=168)),
        "activated_at": None,
        "has_active_manager": False,
        "no_manager_warning": False,
        "created_at": _iso(FIXED_NOW),
        "updated_at": _iso(FIXED_NOW),
    }
    assert body["box"] == {
        "profile_id": profile_id,
        "size": 4,
        "compartments": [
            {"number": 1, "medication": None},
            {"number": 2, "medication": None},
            {"number": 3, "medication": None},
            {"number": 4, "medication": None},
        ],
        "outside_box": [],
        "layout_ack_required": False,
        "layout_changed_at": None,
        "layout_acknowledged_at": None,
        "layout_acknowledged_by": None,
    }
    assert body["access"]["actor_type"] == "companion"
    assert body["access"]["role"] == "manager"
    assert body["access"]["link_status"] == "setup"
    assert body["access"]["is_creator"] is True
    assert body["access"]["link_id"]

    rows = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )
    assert len(rows) == 1
    stored = rows[0]
    assert str(stored["created_by_user_id"]) == user["id"]
    assert stored["status"] == "pending_activation"
    assert stored["setup_expires_at"] == FIXED_NOW + timedelta(hours=168)
    assert stored["activated_at"] is None
    assert stored["dose_generated_through"] is None

    links = fetch_rows(
        database_url,
        "SELECT * FROM companion_links WHERE care_profile_id = CAST(:id AS uuid)",
        id=profile_id,
    )
    assert len(links) == 1
    assert str(links[0]["id"]) == body["access"]["link_id"]
    assert str(links[0]["user_id"]) == user["id"]
    assert links[0]["role"] == "manager"
    assert links[0]["status"] == "setup"
    assert links[0]["is_creator"] is True

    boxes = fetch_rows(
        database_url,
        "SELECT * FROM pill_boxes WHERE care_profile_id = CAST(:id AS uuid)",
        id=profile_id,
    )
    assert len(boxes) == 1
    assert boxes[0]["size"] == 4
    assert boxes[0]["layout_ack_required"] is False

    assert _count(database_url, "dose_events") == 0
    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'profile.draft_created'",
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit["action"] == "profile.draft_created"
    assert audit["actor_type"] == "companion"
    assert str(audit["actor_id"]) == user["id"]
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "care_profile"
    assert str(audit["target_id"]) == profile_id
    assert audit["meta"] == {}
    assert audit["created_at"] == FIXED_NOW


def test_create_draft_custom_values_and_validation(
    client: TestClient, database_url: str
) -> None:
    token, _ = _register(client)

    created = _create_profile(
        client,
        token,
        elder_display_name="پدر",
        timezone="Europe/Berlin",
        pill_box_size=2,
    )
    assert created["profile"]["elder_display_name"] == "پدر"
    assert created["profile"]["timezone"] == "Europe/Berlin"
    assert created["box"]["size"] == 2
    assert len(created["box"]["compartments"]) == 2

    invalid_payloads: list[tuple[dict[str, Any], str, str]] = [
        ({}, "elder_display_name", "missing"),
        (
            {"elder_display_name": "   "},
            "elder_display_name",
            "invalid_elder_display_name",
        ),
        (
            {"elder_display_name": "x" * 81},
            "elder_display_name",
            "invalid_elder_display_name",
        ),
        (
            {"elder_display_name": "مادر", "timezone": "Mars/Phobos"},
            "timezone",
            "invalid_timezone",
        ),
        (
            {"elder_display_name": "مادر", "timezone": ""},
            "timezone",
            "invalid_timezone",
        ),
        (
            {"elder_display_name": "مادر", "pill_box_size": 3},
            "pill_box_size",
            "invalid_pill_box_size",
        ),
        (
            {"elder_display_name": "مادر", "pill_box_size": 8},
            "pill_box_size",
            "invalid_pill_box_size",
        ),
    ]
    for payload, field, code in invalid_payloads:
        response = client.post(
            f"{API}/care-profiles", json=payload, headers=bearer(token)
        )
        assert response.status_code == 422, (payload, response.text)
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert any(
            item["field"] == field and item["code"] == code for item in error["details"]
        ), error

    assert _count(database_url, "care_profiles") == 1
    assert _count(database_url, "audit_logs", "action = 'profile.draft_created'") == 1


def test_list_profiles_order_pagination_and_revoked_omitted(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    p1 = _create_profile(client, token, elder_display_name="اول")["profile"]["id"]
    clock.advance(minutes=1)
    p2 = _create_profile(client, token, elder_display_name="دوم")
    clock.advance(minutes=1)
    p3 = _create_profile(client, token, elder_display_name="سوم")["profile"]["id"]
    revoke_link(database_url, p1)
    activate_profile(
        database_url,
        p2["profile"]["id"],
        activated_at=FIXED_NOW + timedelta(minutes=1),
    )

    response = client.get(f"{API}/care-profiles", headers=bearer(token))
    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {"limit": 20, "offset": 0, "total": 2}
    assert [item["id"] for item in body["items"]] == [p3, p2["profile"]["id"]]
    active_item = body["items"][1]
    assert active_item["status"] == "active"
    assert active_item["link_status"] == "active"
    assert active_item["role"] == "manager"
    assert active_item["is_creator"] is True
    assert active_item["has_active_manager"] is True
    assert active_item["no_manager_warning"] is False
    assert active_item["pill_box_size"] == 4
    assert active_item["setup_expires_at"] is None
    draft_item = body["items"][0]
    assert draft_item["status"] == "pending_activation"
    assert draft_item["link_status"] == "setup"
    assert draft_item["has_active_manager"] is False
    assert draft_item["no_manager_warning"] is False

    first = client.get(
        f"{API}/care-profiles",
        params={"limit": 1, "offset": 0},
        headers=bearer(token),
    )
    assert first.status_code == 200
    assert first.json()["meta"] == {"limit": 1, "offset": 0, "total": 2}
    assert [item["id"] for item in first.json()["items"]] == [p3]

    second = client.get(
        f"{API}/care-profiles",
        params={"limit": 1, "offset": 1},
        headers=bearer(token),
    )
    assert second.status_code == 200
    assert second.json()["meta"] == {"limit": 1, "offset": 1, "total": 2}
    assert [item["id"] for item in second.json()["items"]] == [p2["profile"]["id"]]

    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
        invalid = client.get(
            f"{API}/care-profiles", params=params, headers=bearer(token)
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "validation_error"


def test_list_active_profiles_runs_catch_up_and_future_generation(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    activated_at = FIXED_NOW - timedelta(days=2)
    activate_profile(
        database_url,
        profile_id,
        activated_at=activated_at,
        dose_generated_through=activated_at,
    )
    med_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url,
        med_id,
        times=["08:00"],
        start_date=date(2026, 12, 26),
    )

    first = client.get(f"{API}/care-profiles", headers=bearer(token))
    assert first.status_code == 200
    assert first.json()["meta"]["total"] == 1

    events = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY scheduled_at",
        id=profile_id,
    )
    assert len(events) == 9
    unknown = [event for event in events if event["status"] == "unknown"]
    scheduled = [event for event in events if event["status"] == "scheduled"]
    assert [event["scheduled_at"] for event in unknown] == [
        datetime(2026, 12, 27, 4, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
    ]
    assert [event["scheduled_at"] for event in scheduled] == [
        datetime(2026, 12, 29, 4, 30, tzinfo=UTC) + timedelta(days=offset)
        for offset in range(7)
    ]
    for event in events:
        assert str(event["care_profile_id"]) == profile_id
        assert event["medication_id"] == med_id
        assert event["dose_amount"] == "۱ قرص"
        assert event["scheduled_local_time"] == time(8, 0)
        assert event["window_minutes"] == 60
        assert event["snooze_minutes"] == 15
        assert event["deadline_at"] == event["scheduled_at"] + timedelta(minutes=60)
        assert event["late_until_at"] == datetime(
            event["scheduled_local_date"].year,
            event["scheduled_local_date"].month,
            event["scheduled_local_date"].day,
            20,
            29,
            59,
            tzinfo=UTC,
        )
        assert event["confirmed_at"] is None
        assert event["snooze_count"] == 0
        assert event["snoozed_until"] is None
        assert event["first_presented_at"] is None

    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_generated_through"] == FIXED_NOW
    assert stored["updated_at"] == FIXED_NOW

    second = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
    assert second.status_code == 200
    assert second.json()["profile"]["status"] == "active"
    assert _count(database_url, "dose_events") == 9


def test_get_draft_detail_box_and_no_events(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token, pill_box_size=4)["profile"]["id"]
    med_one = insert_medication(
        database_url, profile_id, name="قرص فشار", compartment_number=1
    )
    med_two = insert_medication(
        database_url, profile_id, name="قطره", compartment_number=None
    )
    insert_medication(
        database_url,
        profile_id,
        name="داروی بایگانی",
        compartment_number=2,
        status="archived",
    )
    med_three = insert_medication(
        database_url, profile_id, name="قرص تیروئید", compartment_number=3
    )
    insert_schedule(
        database_url, med_one, times=["08:00"], start_date=date(2026, 12, 28)
    )

    response = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))

    assert response.status_code == 200
    body = response.json()
    assert body["profile"]["status"] == "pending_activation"
    assert body["access"]["actor_type"] == "companion"
    assert body["access"]["role"] == "manager"
    assert body["access"]["link_status"] == "setup"
    assert body["access"]["is_creator"] is True
    compartments = body["box"]["compartments"]
    assert [item["number"] for item in compartments] == [1, 2, 3, 4]
    assert compartments[0]["medication"] == {
        "id": str(med_one),
        "name": "قرص فشار",
    }
    assert compartments[1]["medication"] is None
    assert compartments[2]["medication"] == {
        "id": str(med_three),
        "name": "قرص تیروئید",
    }
    assert compartments[3]["medication"] is None
    assert body["box"]["outside_box"] == [{"id": str(med_two), "name": "قطره"}]
    assert _count(database_url, "dose_events") == 0
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_generated_through"] is None


def test_access_control_other_companion_revoked_link_and_missing(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    owner_token, _ = _register(client)
    other_token, _ = _register(client, username="ali", display_name="علی")
    profile_id = _create_profile(client, owner_token)["profile"]["id"]

    for token in (other_token,):
        detail = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
        assert detail.status_code == 404
        assert detail.json()["error"]["code"] == "not_found"
        patch = client.patch(
            f"{API}/care-profiles/{profile_id}",
            json={"dose_window_minutes": 90},
            headers=bearer(token),
        )
        assert patch.status_code == 404
        assert patch.json()["error"]["code"] == "not_found"
        listing = client.get(f"{API}/care-profiles", headers=bearer(token))
        assert listing.status_code == 200
        assert listing.json() == {
            "items": [],
            "meta": {"limit": 20, "offset": 0, "total": 0},
        }

    activate_profile(database_url, profile_id)
    revoked_owner = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(owner_token)
    )
    assert revoked_owner.status_code == 200
    revoke_link(database_url, profile_id)
    for token in (owner_token, other_token):
        detail = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
        assert detail.status_code == 404
        patch = client.patch(
            f"{API}/care-profiles/{profile_id}",
            json={"dose_window_minutes": 90},
            headers=bearer(token),
        )
        assert patch.status_code == 404
    owner_list = client.get(f"{API}/care-profiles", headers=bearer(owner_token))
    assert owner_list.json()["meta"]["total"] == 0

    missing = str(uuid4())
    assert (
        client.get(
            f"{API}/care-profiles/{missing}", headers=bearer(owner_token)
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"{API}/care-profiles/{missing}",
            json={"elder_display_name": "x"},
            headers=bearer(owner_token),
        ).status_code
        == 404
    )


def test_patch_draft_settings_validation_and_audit(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, user = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    med_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url, med_id, times=["08:00"], start_date=date(2026, 12, 28)
    )
    clock.advance(minutes=5)

    updated = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={
            "elder_display_name": "  پدر  ",
            "timezone": "Europe/Berlin",
            "dose_window_minutes": 90,
            "snooze_minutes": 20,
        },
        headers=bearer(token),
    )
    assert updated.status_code == 200, updated.text
    profile = updated.json()["profile"]
    assert profile["elder_display_name"] == "پدر"
    assert profile["timezone"] == "Europe/Berlin"
    assert profile["dose_window_minutes"] == 90
    assert profile["snooze_minutes"] == 20
    assert profile["status"] == "pending_activation"
    assert profile["setup_expires_at"] == _iso(FIXED_NOW + timedelta(hours=168))
    assert profile["updated_at"] == _iso(FIXED_NOW + timedelta(minutes=5))
    assert _count(database_url, "dose_events") == 0
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_generated_through"] is None

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY created_at, id",
        id=profile_id,
    )
    assert [row["action"] for row in audits] == [
        "profile.draft_created",
        "profile.settings_updated",
    ]
    audit = audits[1]
    assert audit["actor_type"] == "companion"
    assert str(audit["actor_id"]) == user["id"]
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "care_profile"
    assert str(audit["target_id"]) == profile_id
    assert audit["meta"] == {}
    assert audit["created_at"] == FIXED_NOW + timedelta(minutes=5)

    invalid_cases: list[tuple[dict[str, Any], str, str]] = [
        ({"dose_window_minutes": 14}, "dose_window_minutes", "invalid_dose_window"),
        ({"dose_window_minutes": 241}, "dose_window_minutes", "invalid_dose_window"),
        ({"snooze_minutes": 4}, "snooze_minutes", "invalid_snooze"),
        ({"snooze_minutes": 61}, "snooze_minutes", "invalid_snooze"),
        ({"timezone": "Not/AZone"}, "timezone", "invalid_timezone"),
        (
            {"elder_display_name": "   "},
            "elder_display_name",
            "invalid_elder_display_name",
        ),
        (
            {"elder_display_name": "y" * 81},
            "elder_display_name",
            "invalid_elder_display_name",
        ),
        (
            {"dose_window_minutes": 30, "snooze_minutes": 30},
            "snooze_minutes",
            "invalid_snooze_window",
        ),
        (
            {"dose_window_minutes": 15},
            "snooze_minutes",
            "invalid_snooze_window",
        ),
    ]
    for payload, field, code in invalid_cases:
        response = client.patch(
            f"{API}/care-profiles/{profile_id}",
            json=payload,
            headers=bearer(token),
        )
        assert response.status_code == 422, (payload, response.text)
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert any(
            item["field"] == field and item["code"] == code for item in error["details"]
        ), error

    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["elder_display_name"] == "پدر"
    assert stored["timezone"] == "Europe/Berlin"
    assert stored["dose_window_minutes"] == 90
    assert stored["snooze_minutes"] == 20
    assert stored["updated_at"] == FIXED_NOW + timedelta(minutes=5)
    profile_audits = "care_profile_id = CAST(:id AS uuid)"
    assert _count(database_url, "audit_logs", profile_audits, id=profile_id) == 2
    assert _count(database_url, "dose_events") == 0

    no_change = client.patch(
        f"{API}/care-profiles/{profile_id}", json={}, headers=bearer(token)
    )
    assert no_change.status_code == 200
    assert no_change.json()["profile"]["updated_at"] == _iso(
        FIXED_NOW + timedelta(minutes=5)
    )
    assert _count(database_url, "audit_logs", profile_audits, id=profile_id) == 2


def test_active_elder_can_read_c6_but_patch_and_companion_endpoints_forbidden(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    med_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url, med_id, times=["08:00"], start_date=date(2026, 12, 28)
    )
    activate_profile(database_url, profile_id)
    _, elder_token = insert_elder_session(database_url, profile_id)

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 200
    assert me.json() == {
        "actor_type": "elder",
        "session_stage": "full",
        "user": None,
        "profile": {
            "id": profile_id,
            "elder_display_name": "مادر",
            "status": "active",
        },
    }

    detail = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["profile"]["status"] == "active"
    assert body["profile"]["has_active_manager"] is True
    assert body["profile"]["no_manager_warning"] is False
    assert body["access"] == {
        "actor_type": "elder",
        "role": None,
        "link_id": None,
        "link_status": None,
        "is_creator": False,
    }
    assert _count(database_url, "dose_events") == 7

    patch = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 90, "snooze_minutes": 20},
        headers=bearer(elder_token),
    )
    assert patch.status_code == 403
    assert patch.json()["error"]["code"] == "forbidden"
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_window_minutes"] == 60
    assert stored["snooze_minutes"] == 15
    assert (
        _count(database_url, "audit_logs", "action = 'profile.settings_updated'") == 0
    )
    snapshots = fetch_rows(
        database_url, "SELECT DISTINCT window_minutes, snooze_minutes FROM dose_events"
    )
    assert snapshots == [{"window_minutes": 60, "snooze_minutes": 15}]

    assert (
        client.get(f"{API}/care-profiles", headers=bearer(elder_token)).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/care-profiles",
            json={"elder_display_name": "دوم"},
            headers=bearer(elder_token),
        ).status_code
        == 403
    )

    other_profile = _create_profile(client, token, elder_display_name="دیگری")[
        "profile"
    ]["id"]
    assert (
        client.get(
            f"{API}/care-profiles/{other_profile}", headers=bearer(elder_token)
        ).status_code
        == 404
    )


def test_pending_elder_c6_and_patch_return_profile_not_active(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    _, elder_token = insert_elder_session(database_url, profile_id)

    me = client.get(f"{API}/auth/me", headers=bearer(elder_token))
    assert me.status_code == 200
    assert me.json()["actor_type"] == "elder"
    assert me.json()["session_stage"] == "consent_pending"
    assert me.json()["profile"]["status"] == "pending_activation"

    get_detail = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(elder_token)
    )
    assert get_detail.status_code == 409
    assert get_detail.json()["error"]["code"] == "profile_not_active"

    patch = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 90},
        headers=bearer(elder_token),
    )
    assert patch.status_code == 409
    assert patch.json()["error"]["code"] == "profile_not_active"

    listing = client.get(f"{API}/care-profiles", headers=bearer(elder_token))
    assert listing.status_code == 403
    assert listing.json()["error"]["code"] == "forbidden"


def test_active_patch_window_and_snooze_catches_up_and_recomputes_future_only(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    activated_at = FIXED_NOW - timedelta(days=1)
    activate_profile(
        database_url,
        profile_id,
        activated_at=activated_at,
        dose_generated_through=activated_at,
    )
    med_id = insert_medication(database_url, profile_id)
    schedule_id = insert_schedule(
        database_url,
        med_id,
        times=["08:00", "20:00"],
        start_date=date(2026, 12, 27),
    )
    existing_future_id = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=med_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 16, 30, tzinfo=UTC),
        status="scheduled",
        local_date=date(2026, 12, 28),
        local_time=time(20, 0),
        window_minutes=60,
        snooze_minutes=15,
        deadline_at=datetime(2026, 12, 28, 17, 30, tzinfo=UTC),
        late_until_at=datetime(2026, 12, 28, 20, 29, 59, tzinfo=UTC),
    )

    response = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 90, "snooze_minutes": 20},
        headers=bearer(token),
    )

    assert response.status_code == 200, response.text
    assert response.json()["profile"]["dose_window_minutes"] == 90
    assert response.json()["profile"]["snooze_minutes"] == 20
    assert response.json()["profile"]["updated_at"] == _iso(FIXED_NOW)
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_generated_through"] == FIXED_NOW

    events = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY scheduled_at",
        id=profile_id,
    )
    unknown = [event for event in events if event["status"] == "unknown"]
    scheduled = [event for event in events if event["status"] == "scheduled"]
    assert [event["scheduled_at"] for event in unknown] == [
        datetime(2026, 12, 27, 16, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
    ]
    for event in unknown:
        assert event["window_minutes"] == 60
        assert event["snooze_minutes"] == 15
        assert event["deadline_at"] == event["scheduled_at"] + timedelta(minutes=60)

    future_daytime = [
        event for event in scheduled if event["scheduled_local_time"] == time(8, 0)
    ]
    assert len(scheduled) == 15
    assert len(future_daytime) == 7
    for event in scheduled:
        assert event["window_minutes"] == 90
        assert event["snooze_minutes"] == 20
        assert event["deadline_at"] == event["scheduled_at"] + timedelta(minutes=90)
        assert event["updated_at"] == FIXED_NOW
    existing = next(event for event in scheduled if event["id"] == existing_future_id)
    assert existing["deadline_at"] == datetime(2026, 12, 28, 18, 0, tzinfo=UTC)
    assert existing["late_until_at"] == datetime(2026, 12, 28, 20, 29, 59, tzinfo=UTC)
    assert all(event["scheduled_at"] > FIXED_NOW for event in scheduled)

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'profile.settings_updated'",
    )
    assert len(audits) == 1
    assert audits[0]["meta"] == {}

    invalid = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 15},
        headers=bearer(token),
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert (
        _count(database_url, "audit_logs", "action = 'profile.settings_updated'") == 1
    )


def test_active_timezone_change_catches_up_cancels_and_regenerates(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    activate_profile(database_url, profile_id)
    med_id = insert_medication(database_url, profile_id)
    insert_schedule(
        database_url,
        med_id,
        times=["08:00", "20:00"],
        start_date=date(2026, 12, 28),
    )
    generated = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
    assert generated.status_code == 200
    assert _count(database_url, "dose_events", "status = 'scheduled'") == 15
    old_events = fetch_rows(
        database_url,
        "SELECT * FROM dose_events ORDER BY scheduled_at, id",
    )
    old_evening = next(
        event
        for event in old_events
        if event["scheduled_at"] == datetime(2026, 12, 28, 16, 30, tzinfo=UTC)
    )

    clock.advance(minutes=5)
    changed = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"timezone": "Europe/Berlin"},
        headers=bearer(token),
    )

    assert changed.status_code == 200, changed.text
    assert changed.json()["profile"]["timezone"] == "Europe/Berlin"
    assert changed.json()["profile"]["updated_at"] == _iso(
        FIXED_NOW + timedelta(minutes=5)
    )
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["dose_generated_through"] == FIXED_NOW + timedelta(minutes=5)

    old_after = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "AND status = 'cancelled' ORDER BY scheduled_at",
        id=profile_id,
    )
    assert len(old_after) == 15
    cancelled_evening = next(
        event for event in old_after if event["id"] == old_evening["id"]
    )
    assert cancelled_evening["scheduled_local_date"] == date(2026, 12, 28)
    assert cancelled_evening["scheduled_local_time"] == time(20, 0)
    assert cancelled_evening["updated_at"] == FIXED_NOW + timedelta(minutes=5)

    new_scheduled = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "AND status = 'scheduled' ORDER BY scheduled_at",
        id=profile_id,
    )
    assert len(new_scheduled) == 15
    assert all(
        event["scheduled_at"] > FIXED_NOW + timedelta(minutes=5)
        for event in new_scheduled
    )
    first_new = new_scheduled[0]
    assert first_new["scheduled_at"] == datetime(2026, 12, 28, 19, 0, tzinfo=UTC)
    assert first_new["scheduled_local_date"] == date(2026, 12, 28)
    assert first_new["scheduled_local_time"] == time(20, 0)
    assert first_new["deadline_at"] == datetime(2026, 12, 28, 20, 0, tzinfo=UTC)
    assert first_new["late_until_at"] == datetime(2026, 12, 28, 22, 59, 59, tzinfo=UTC)
    next_morning = next(
        event
        for event in new_scheduled
        if event["scheduled_at"] == datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
    )
    assert next_morning["scheduled_local_time"] == time(8, 0)
    assert next_morning["window_minutes"] == 60
    assert next_morning["snooze_minutes"] == 15
    assert _count(database_url, "dose_events", "status = 'unknown'") == 0

    audit = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'profile.settings_updated'",
    )
    assert len(audit) == 1
    assert audit[0]["meta"] == {}


def test_timezone_duplicate_today_warning_rolls_back_then_confirms(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, user = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    activate_profile(database_url, profile_id)
    med_id = insert_medication(database_url, profile_id, name="قرص فشار")
    schedule_id = insert_schedule(
        database_url,
        med_id,
        times=["08:00", "20:00"],
        start_date=date(2026, 12, 28),
    )
    confirmed_id = insert_dose(
        database_url,
        profile_id=profile_id,
        medication_id=med_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
        status="confirmed",
        local_date=date(2026, 12, 28),
        local_time=time(8, 0),
        window_minutes=60,
        snooze_minutes=15,
        deadline_at=datetime(2026, 12, 28, 5, 30, tzinfo=UTC),
        late_until_at=datetime(2026, 12, 28, 20, 29, 59, tzinfo=UTC),
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
        confirmed_at=datetime(2026, 12, 28, 4, 35, tzinfo=UTC),
    )
    generated = client.get(f"{API}/care-profiles/{profile_id}", headers=bearer(token))
    assert generated.status_code == 200
    assert _count(database_url, "dose_events") == 16
    clock.advance(minutes=5)
    now = FIXED_NOW + timedelta(minutes=5)

    warned = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"timezone": "Europe/Moscow"},
        headers=bearer(token),
    )

    assert warned.status_code == 409, warned.text
    error = warned.json()["error"]
    assert error["code"] == "duplicate_today_warning"
    assert error["details"] == {
        "medications": [
            {
                "medication_id": str(med_id),
                "medication_name": "قرص فشار",
                "confirmed_times": ["2026-12-28T04:35:00Z"],
            }
        ]
    }
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["timezone"] == "Asia/Tehran"
    assert stored["updated_at"] == FIXED_NOW
    assert stored["dose_generated_through"] == FIXED_NOW
    assert _count(database_url, "dose_events") == 16
    assert (
        _count(
            database_url,
            "dose_events",
            "scheduled_at = :at",
            at=datetime(2026, 12, 28, 17, 0, tzinfo=UTC),
        )
        == 0
    )
    assert _count(database_url, "dose_events", "status = 'cancelled'") == 0
    assert (
        _count(database_url, "audit_logs", "action = 'profile.settings_updated'") == 0
    )

    confirmed = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={
            "timezone": "Europe/Moscow",
            "confirm_duplicate_today": True,
        },
        headers=bearer(token),
    )

    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["profile"]["timezone"] == "Europe/Moscow"
    assert confirmed.json()["profile"]["updated_at"] == _iso(now)
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["timezone"] == "Europe/Moscow"
    assert stored["dose_generated_through"] == now
    assert _count(database_url, "dose_events", "status = 'confirmed'") == 1
    kept_confirmed = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE id = CAST(:id AS uuid)",
        id=confirmed_id,
    )[0]
    assert kept_confirmed["status"] == "confirmed"
    assert kept_confirmed["scheduled_at"] == datetime(2026, 12, 28, 4, 30, tzinfo=UTC)
    assert kept_confirmed["confirmed_at"] == datetime(2026, 12, 28, 4, 35, tzinfo=UTC)
    assert kept_confirmed["window_minutes"] == 60
    cancelled = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "AND status = 'cancelled'",
        id=profile_id,
    )
    assert len(cancelled) == 15
    new_scheduled = fetch_rows(
        database_url,
        "SELECT * FROM dose_events WHERE care_profile_id = CAST(:id AS uuid) "
        "AND status = 'scheduled' ORDER BY scheduled_at",
        id=profile_id,
    )
    assert len(new_scheduled) == 15
    new_today = new_scheduled[0]
    assert new_today["scheduled_at"] == datetime(2026, 12, 28, 17, 0, tzinfo=UTC)
    assert new_today["scheduled_local_date"] == date(2026, 12, 28)
    assert new_today["scheduled_local_time"] == time(20, 0)
    assert new_today["deadline_at"] == datetime(2026, 12, 28, 18, 0, tzinfo=UTC)
    assert new_today["late_until_at"] == datetime(2026, 12, 28, 20, 59, 59, tzinfo=UTC)
    assert all(event["scheduled_at"] > now for event in new_scheduled)

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'profile.settings_updated' "
        "ORDER BY created_at, id",
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit["actor_type"] == "companion"
    assert str(audit["actor_id"]) == user["id"]
    assert str(audit["care_profile_id"]) == profile_id
    assert audit["target_type"] == "care_profile"
    assert str(audit["target_id"]) == profile_id
    assert audit["meta"] == {"duplicate_today_acknowledged": True}
    assert audit["created_at"] == now

    clock.advance(minutes=1)
    later = FIXED_NOW + timedelta(minutes=6)
    window_change = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"dose_window_minutes": 90, "confirm_duplicate_today": True},
        headers=bearer(token),
    )
    assert window_change.status_code == 200, window_change.text
    assert window_change.json()["profile"]["dose_window_minutes"] == 90
    assert window_change.json()["profile"]["updated_at"] == _iso(later)
    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE action = 'profile.settings_updated' "
        "ORDER BY created_at, id",
    )
    assert len(audits) == 2
    assert audits[1]["meta"] == {}
    assert audits[1]["created_at"] == later


def test_duplicate_today_warning_sorts_medications_and_confirmed_times(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    activate_profile(database_url, profile_id)

    med_a = insert_medication(database_url, profile_id, name="قرص فشار")
    schedule_a = insert_schedule(
        database_url,
        med_a,
        times=["07:00", "08:00", "20:00"],
        start_date=date(2026, 12, 28),
    )
    med_b = insert_medication(database_url, profile_id, name="قطره")
    schedule_b = insert_schedule(
        database_url,
        med_b,
        times=["07:00", "08:00", "20:00"],
        start_date=date(2026, 12, 28),
    )
    med_c = insert_medication(database_url, profile_id, name="ویتامین")
    schedule_c = insert_schedule(
        database_url,
        med_c,
        times=["08:00"],
        start_date=date(2026, 12, 28),
    )

    def add_confirmed(
        med_id: str,
        schedule_id: str,
        scheduled_at: datetime,
        confirmed_at: datetime,
        local_time: time,
    ) -> None:
        insert_dose(
            database_url,
            profile_id=profile_id,
            medication_id=med_id,
            schedule_id=schedule_id,
            scheduled_at=scheduled_at,
            status="confirmed",
            local_date=date(2026, 12, 28),
            local_time=local_time,
            window_minutes=60,
            snooze_minutes=15,
            deadline_at=scheduled_at + timedelta(minutes=60),
            late_until_at=datetime(2026, 12, 28, 20, 29, 59, tzinfo=UTC),
            confirmation_timing="on_time",
            pre_confirm_status="scheduled",
            confirmed_at=confirmed_at,
        )

    add_confirmed(
        med_a,
        schedule_a,
        datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 4, 35, tzinfo=UTC),
        time(8, 0),
    )
    add_confirmed(
        med_a,
        schedule_a,
        datetime(2026, 12, 28, 3, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 3, 35, tzinfo=UTC),
        time(7, 0),
    )
    add_confirmed(
        med_b,
        schedule_b,
        datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 4, 45, tzinfo=UTC),
        time(8, 0),
    )
    add_confirmed(
        med_c,
        schedule_c,
        datetime(2026, 12, 28, 4, 30, tzinfo=UTC),
        datetime(2026, 12, 28, 4, 40, tzinfo=UTC),
        time(8, 0),
    )

    response = client.patch(
        f"{API}/care-profiles/{profile_id}",
        json={"timezone": "Europe/Moscow"},
        headers=bearer(token),
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "duplicate_today_warning"
    meds = error["details"]["medications"]
    assert meds == [
        {
            "medication_id": str(med_a),
            "medication_name": "قرص فشار",
            "confirmed_times": [
                "2026-12-28T03:35:00Z",
                "2026-12-28T04:35:00Z",
            ],
        },
        {
            "medication_id": str(med_b),
            "medication_name": "قطره",
            "confirmed_times": ["2026-12-28T04:45:00Z"],
        },
    ]
    stored = fetch_rows(
        database_url,
        "SELECT * FROM care_profiles WHERE id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]
    assert stored["timezone"] == "Asia/Tehran"
    assert stored["dose_generated_through"] == FIXED_NOW
    assert (
        _count(database_url, "audit_logs", "action = 'profile.settings_updated'") == 0
    )


def test_draft_expiry_purges_all_data_keeps_audit_and_invalidates_session(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, user = _register(client)
    created = client.post(
        f"{API}/care-profiles",
        json={"elder_display_name": "مادر"},
        headers=bearer(token),
    )
    assert created.status_code == 201
    profile_id = created.json()["profile"]["id"]
    box_id = fetch_rows(
        database_url,
        "SELECT id FROM pill_boxes WHERE care_profile_id = CAST(:id AS uuid)",
        id=profile_id,
    )[0]["id"]
    link_id = created.json()["access"]["link_id"]
    med_id = insert_medication(database_url, profile_id)
    schedule_id = insert_schedule(
        database_url, med_id, times=["08:00"], start_date=date(2026, 12, 28)
    )
    appointment_id = str(uuid4())
    execute_write(
        database_url,
        "INSERT INTO appointments (id, care_profile_id, doctor_name, starts_at) "
        "VALUES (CAST(:id AS uuid), CAST(:pid AS uuid), 'دکتر رضایی', :at)",
        id=appointment_id,
        pid=profile_id,
        at=datetime(2026, 12, 30, 7, 0, tzinfo=UTC),
    )
    challenge_id = str(uuid4())
    execute_write(
        database_url,
        "INSERT INTO elder_login_challenges (id, care_profile_id, "
        "created_by_user_id, code_hash, expires_at) VALUES "
        "(CAST(:id AS uuid), CAST(:pid AS uuid), CAST(:uid AS uuid), :hash, :at)",
        id=challenge_id,
        pid=profile_id,
        uid=user["id"],
        hash="hashed-code",
        at=FIXED_NOW + timedelta(minutes=5),
    )
    elder_session_id, elder_token = insert_elder_session(database_url, profile_id)
    assert client.get(f"{API}/auth/me", headers=bearer(elder_token)).status_code == 200
    assert _count(database_url, "dose_events") == 0

    expires_at = FIXED_NOW + timedelta(hours=168)
    clock.now = expires_at - timedelta(seconds=1)
    token_before = _login(client)
    before = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(token_before)
    )
    assert before.status_code == 200
    assert before.json()["profile"]["setup_expires_at"] == _iso(expires_at)

    clock.now = expires_at
    token_at_expiry = _login(client)
    listed = client.get(f"{API}/care-profiles", headers=bearer(token_at_expiry))
    assert listed.status_code == 200
    assert listed.json() == {
        "items": [],
        "meta": {"limit": 20, "offset": 0, "total": 0},
    }

    for table, params in (
        ("care_profiles", {"id": profile_id, "col": "id"}),
        ("pill_boxes", {"id": profile_id, "col": "care_profile_id"}),
        ("companion_links", {"id": profile_id, "col": "care_profile_id"}),
        ("medications", {"id": profile_id, "col": "care_profile_id"}),
        ("schedules", {"id": med_id, "col": "medication_id"}),
        ("appointments", {"id": profile_id, "col": "care_profile_id"}),
        (
            "elder_login_challenges",
            {"id": profile_id, "col": "care_profile_id"},
        ),
    ):
        assert (
            _count(
                database_url,
                table,
                f"{params['col']} = CAST(:id AS uuid)",
                id=params["id"],
            )
            == 0
        ), table
    assert (
        _count(
            database_url,
            "auth_sessions",
            "care_profile_id = CAST(:id AS uuid)",
            id=profile_id,
        )
        == 0
    )

    fresh_elder_token = create_access_token(
        session_id=elder_session_id,
        actor_type="elder",
        now=expires_at,
        ttl_seconds=900,
        secret_key=get_settings().secret_key,
    )
    assert (
        client.get(f"{API}/auth/me", headers=bearer(fresh_elder_token)).status_code
        == 401
    )
    missing = client.get(
        f"{API}/care-profiles/{profile_id}", headers=bearer(token_at_expiry)
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    audits = fetch_rows(
        database_url,
        "SELECT * FROM audit_logs WHERE care_profile_id = CAST(:id AS uuid) "
        "ORDER BY created_at, action",
        id=profile_id,
    )
    assert [row["action"] for row in audits] == [
        "profile.draft_created",
        "profile.draft_expired",
    ]
    draft_audit, expiry_audit = audits
    assert str(draft_audit["care_profile_id"]) == profile_id
    assert draft_audit["actor_type"] == "companion"
    assert str(draft_audit["actor_id"]) == user["id"]
    assert draft_audit["meta"] == {}
    assert expiry_audit["actor_type"] == "system"
    assert expiry_audit["actor_id"] is None
    assert str(expiry_audit["care_profile_id"]) == profile_id
    assert expiry_audit["target_type"] is None
    assert expiry_audit["target_id"] is None
    assert expiry_audit["meta"] == {}
    assert expiry_audit["created_at"] == expires_at
    assert all(
        (
            box_id,
            link_id,
            schedule_id,
            appointment_id,
            challenge_id,
            elder_session_id,
        )
    )


def test_concurrent_expiry_purge_runs_once(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token, _ = _register(client)
    profile_id = _create_profile(client, token)["profile"]["id"]
    expires_at = FIXED_NOW + timedelta(hours=168)

    async def race() -> list[int]:
        engine = create_async_engine(database_url)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        try:

            async def run_one() -> int:
                async with session_factory() as session:
                    return await purge_expired_drafts(session, now=expires_at)

            return list(await asyncio.gather(run_one(), run_one()))
        finally:
            await engine.dispose()

    results = asyncio.run(race())

    assert sorted(results) == [0, 1]
    assert _count(database_url, "care_profiles") == 0
    assert _count(database_url, "pill_boxes") == 0
    assert _count(database_url, "companion_links") == 0
    audits = fetch_rows(
        database_url, "SELECT * FROM audit_logs WHERE action = 'profile.draft_expired'"
    )
    assert len(audits) == 1
    assert audits[0]["actor_type"] == "system"
    assert audits[0]["actor_id"] is None
    assert str(audits[0]["care_profile_id"]) == profile_id
    assert audits[0]["meta"] == {}
    assert audits[0]["target_type"] is None
    assert audits[0]["target_id"] is None


def test_openapi_lists_care_profile_endpoints(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/care-profiles" in paths
    assert "get" in paths["/api/v1/care-profiles"]
    assert "post" in paths["/api/v1/care-profiles"]
    assert "get" in paths["/api/v1/care-profiles/{profile_id}"]
    assert "patch" in paths["/api/v1/care-profiles/{profile_id}"]
