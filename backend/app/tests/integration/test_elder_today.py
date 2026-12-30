from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.v1.deps import get_now
from app.core.timezones import late_until_utc
from app.db.session import get_engine
from app.main import app
from app.tests.integration.care_profile_test_utils import (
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


def _today_event(
    database_url: str,
    *,
    profile_id: str,
    medication_id: str,
    schedule_id: str,
    scheduled_at: datetime,
    timezone: str,
    status: str = "scheduled",
    deadline_at: datetime | None = None,
    late_until_at: datetime | None = None,
    first_presented_at: datetime | None = None,
    snooze_count: int = 0,
    snoozed_until: datetime | None = None,
    confirmed_at: datetime | None = None,
    confirmation_timing: str | None = None,
    pre_confirm_status: str | None = None,
) -> str:
    tz = ZoneInfo(timezone)
    local = scheduled_at.astimezone(tz)
    deadline = deadline_at or scheduled_at + timedelta(minutes=60)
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
        deadline_at=deadline,
        late_until_at=late_until,
        confirmed_at=confirmed_at,
        confirmation_timing=confirmation_timing,
        pre_confirm_status=pre_confirm_status,
    )
    if first_presented_at is not None or snooze_count or snoozed_until is not None:
        execute_write(
            database_url,
            "UPDATE dose_events SET first_presented_at = :first_presented_at, "
            "snooze_count = :snooze_count, snoozed_until = :snoozed_until "
            "WHERE id = CAST(:dose_id AS uuid)",
            first_presented_at=first_presented_at,
            snooze_count=snooze_count,
            snoozed_until=snoozed_until,
            dose_id=str(dose_id),
        )
    return str(dose_id)


def _create_active_profile(
    client: TestClient,
    database_url: str,
    clock: FakeClock,
    *,
    timezone: str = "Asia/Tehran",
    watermark: datetime | None = None,
    schedule_times: list[str] | None = None,
    schedule_start: date | None = None,
) -> tuple[str, str, str, str, str]:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token, timezone=timezone)
    local_today = clock.now.astimezone(ZoneInfo(timezone)).date()
    medication_id = insert_medication(database_url, profile_id)
    schedule_id = insert_schedule(
        database_url,
        medication_id,
        times=schedule_times or ["15:00"],
        start_date=schedule_start or local_today + timedelta(days=8),
    )
    activation = watermark or clock.now
    activate_profile(
        database_url,
        profile_id,
        activated_at=activation,
        dose_generated_through=activation,
    )
    _session_id, elder_token = insert_elder_session(
        database_url, profile_id, now=clock.now
    )
    return (
        companion_token,
        profile_id,
        str(medication_id),
        str(schedule_id),
        elder_token,
    )


def test_elder_today_runs_catchup_and_returns_profile_box_warning_and_next_appointment(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token = _register(client)
    profile_id = _create_profile(client, companion_token)
    medication_id = insert_medication(database_url, profile_id, compartment_number=1)
    local_today = clock.now.astimezone(ZoneInfo("Asia/Tehran")).date()
    insert_schedule(
        database_url,
        medication_id,
        times=["13:25", "20:00"],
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
    appointment = client.post(
        f"{API}/care-profiles/{profile_id}/appointments",
        json={
            "doctor_name": "دکتر رضایی",
            "starts_at": "2026-12-28T10:00:00Z",
        },
        headers=bearer(companion_token),
    )
    assert appointment.status_code == 201, appointment.text

    response = client.get(f"{API}/elder/today", headers=bearer(elder_token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["server_time"] == "2026-12-28T10:00:00Z"
    assert body["profile"] == {
        "id": profile_id,
        "elder_display_name": "مادر",
        "timezone": "Asia/Tehran",
        "local_date": "2026-12-28",
        "local_time": "13:30:00",
    }
    assert body["box"]["size"] == 4
    assert body["warnings"] == {"no_active_manager": False}
    assert body["next_appointment"]["id"] == appointment.json()["id"]
    assert body["next_appointment"]["starts_at"] == "2026-12-28T10:00:00Z"
    assert [dose["status"] for dose in body["doses"]] == ["unknown", "scheduled"]
    assert body["doses"][0]["scheduled_local_time"] == "13:25:00"
    assert body["doses"][0]["can_confirm_late"] is True
    assert body["doses"][0]["can_confirm"] is False
    assert body["doses"][1]["scheduled_local_time"] == "20:00:00"
    assert body["doses"][1]["can_confirm"] is False
    assert body["doses"][1]["can_snooze"] is False
    assert len(body["overdue"]) == 0
    stored = fetch_rows(
        database_url,
        "SELECT dose_generated_through FROM care_profiles "
        "WHERE id = CAST(:profile_id AS uuid)",
        profile_id=profile_id,
    )[0]["dose_generated_through"]
    assert stored == clock.now


def test_today_includes_cross_midnight_carry_over_and_resolves_overdue(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    clock.now = datetime(2026, 12, 28, 20, 30, 30, tzinfo=UTC)
    timezone = "Asia/Tehran"
    companion_token, profile_id, medication_id, schedule_id, elder_token = (
        _create_active_profile(client, database_url, clock, timezone=timezone)
    )
    previous_date = date(2026, 12, 28)

    carry_at = datetime(2026, 12, 28, 20, 0, tzinfo=UTC)
    carry_deadline = datetime(2026, 12, 28, 20, 45, tzinfo=UTC)
    carry_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=carry_at,
        timezone=timezone,
        deadline_at=carry_deadline,
        snooze_count=1,
        snoozed_until=datetime(2026, 12, 28, 20, 40, tzinfo=UTC),
    )
    confirmed_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 20, 29, 30, tzinfo=UTC),
        timezone=timezone,
        status="confirmed",
        deadline_at=datetime(2026, 12, 28, 21, 29, 30, tzinfo=UTC),
        confirmed_at=datetime(2026, 12, 28, 20, 29, 30, tzinfo=UTC),
        confirmation_timing="on_time",
        pre_confirm_status="scheduled",
    )
    presented_overdue_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 19, 0, tzinfo=UTC),
        timezone=timezone,
        deadline_at=datetime(2026, 12, 28, 20, 15, tzinfo=UTC),
        late_until_at=datetime(2026, 12, 29, 20, 29, 59, tzinfo=UTC),
        first_presented_at=datetime(2026, 12, 28, 19, 5, tzinfo=UTC),
    )
    unknown_overdue_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 18, 0, tzinfo=UTC),
        timezone=timezone,
        status="unknown",
        deadline_at=datetime(2026, 12, 28, 20, 0, tzinfo=UTC),
        late_until_at=clock.now + timedelta(seconds=90),
    )
    expired_late_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 17, 0, tzinfo=UTC),
        timezone=timezone,
        status="unknown",
        deadline_at=datetime(2026, 12, 28, 18, 0, tzinfo=UTC),
        late_until_at=clock.now - timedelta(seconds=1),
    )
    today_late_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 20, 30, tzinfo=UTC),
        timezone=timezone,
        status="unknown",
        deadline_at=datetime(2026, 12, 28, 20, 30, 15, tzinfo=UTC),
        late_until_at=datetime(2026, 12, 29, 20, 29, 59, tzinfo=UTC),
    )
    cancelled_id = _today_event(
        database_url,
        profile_id=profile_id,
        medication_id=medication_id,
        schedule_id=schedule_id,
        scheduled_at=datetime(2026, 12, 28, 16, 0, tzinfo=UTC),
        timezone=timezone,
        status="cancelled",
        deadline_at=datetime(2026, 12, 28, 17, 0, tzinfo=UTC),
    )

    response = client.get(f"{API}/elder/today", headers=bearer(elder_token))

    assert response.status_code == 200, response.text
    assert response.json()["profile"]["local_date"] == "2026-12-29"
    assert response.json()["profile"]["local_time"] == "00:00:30"
    assert response.json()["warnings"]["no_active_manager"] is False
    doses = response.json()["doses"]
    assert [dose["id"] for dose in doses] == [carry_id, confirmed_id, today_late_id]
    assert [dose["status"] for dose in doses] == [
        "scheduled",
        "confirmed",
        "unknown",
    ]
    assert doses[0]["scheduled_local_date"] == previous_date.isoformat()
    assert doses[1]["can_undo_confirm"] is True
    assert doses[0]["snoozed_until"] == "2026-12-28T20:40:00Z"
    assert [dose["id"] for dose in response.json()["overdue"]] == [
        unknown_overdue_id,
        presented_overdue_id,
    ]
    assert [dose["status"] for dose in response.json()["overdue"]] == [
        "unknown",
        "unconfirmed",
    ]
    assert all(
        dose["id"] != cancelled_id for dose in doses + response.json()["overdue"]
    )
    assert all(dose["id"] != today_late_id for dose in response.json()["overdue"])
    assert (
        fetch_rows(
            database_url,
            "SELECT status FROM dose_events WHERE id = CAST(:id AS uuid)",
            id=expired_late_id,
        )[0]["status"]
        == "unknown"
    )

    clock.advance(seconds=90)
    second = client.get(f"{API}/elder/today", headers=bearer(elder_token))
    assert second.status_code == 200
    assert confirmed_id not in {dose["id"] for dose in second.json()["doses"]}
    assert unknown_overdue_id in {dose["id"] for dose in second.json()["overdue"]}
    assert carry_id in {dose["id"] for dose in second.json()["doses"]}

    clock.advance(seconds=1)
    after_cutoff = client.get(f"{API}/elder/today", headers=bearer(elder_token))
    assert after_cutoff.status_code == 200
    assert unknown_overdue_id not in {
        dose["id"] for dose in after_cutoff.json()["overdue"]
    }
    assert response.json()["doses"][0]["confirmed_times_today"] == []


def test_today_shows_missing_manager_warning_and_enforces_elder_session(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    companion_token, profile_id, _, _, elder_token = _create_active_profile(
        client, database_url, clock
    )
    execute_write(
        database_url,
        "UPDATE companion_links SET status = 'revoked', consent_revoked_at = :now "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        now=clock.now,
        profile_id=profile_id,
    )
    response = client.get(f"{API}/elder/today", headers=bearer(elder_token))
    assert response.status_code == 200
    assert response.json()["warnings"]["no_active_manager"] is True

    companion_denied = client.get(f"{API}/elder/today", headers=bearer(companion_token))
    assert companion_denied.status_code == 403


def test_pending_elder_cannot_read_today_before_consent(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    token = _register(client)
    profile_id = _create_profile(client, token)
    _, elder_token = insert_elder_session(database_url, profile_id, now=clock.now)

    response = client.get(f"{API}/elder/today", headers=bearer(elder_token))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "profile_not_active"


def test_today_query_count_does_not_grow_with_dose_count(
    client: TestClient, database_url: str, clock: FakeClock
) -> None:
    _, profile_id, medication_id, schedule_id, elder_token = _create_active_profile(
        client, database_url, clock
    )
    for offset in range(1, 2):
        _today_event(
            database_url,
            profile_id=profile_id,
            medication_id=medication_id,
            schedule_id=schedule_id,
            scheduled_at=clock.now - timedelta(minutes=offset),
            timezone="Asia/Tehran",
        )

    def request_and_count_selects() -> tuple[int, int]:
        statements: list[str] = []

        def capture_selects(
            connection: object,
            cursor: object,
            statement: str,
            parameters: object,
            context: object,
            executemany: bool,
        ) -> None:
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", capture_selects)
        try:
            response = client.get(f"{API}/elder/today", headers=bearer(elder_token))
        finally:
            event.remove(engine, "before_cursor_execute", capture_selects)
        assert response.status_code == 200, response.text
        return len(response.json()["doses"]), len(statements)

    one_dose_count, one_dose_selects = request_and_count_selects()
    assert one_dose_count == 1
    for offset in range(2, 21):
        _today_event(
            database_url,
            profile_id=profile_id,
            medication_id=medication_id,
            schedule_id=schedule_id,
            scheduled_at=clock.now - timedelta(minutes=offset),
            timezone="Asia/Tehran",
        )
    many_dose_count, many_dose_selects = request_and_count_selects()
    assert many_dose_count == 20
    assert many_dose_selects == one_dose_selects
