import asyncio
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.security import create_access_token

FIXED_NOW = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
PASSWORD = "correct-horse-battery"


class FakeClock:
    def __init__(self, now: datetime = FIXED_NOW) -> None:
        self.now = now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def register_companion(
    client: TestClient,
    *,
    username: str = "sara",
    display_name: str = "سارا",
) -> Any:
    return client.post(
        "/api/v1/auth/companion/register",
        json={
            "username": username,
            "display_name": display_name,
            "password": PASSWORD,
        },
    )


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def fetch_rows(database_url: str, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text(sql), params)
                return [dict(row._mapping) for row in result]
        finally:
            await engine.dispose()

    return asyncio.run(run())


def execute_write(database_url: str, sql: str, **params: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql), params)
                return (
                    [dict(row._mapping) for row in result]
                    if result.returns_rows
                    else []
                )
        finally:
            await engine.dispose()

    return asyncio.run(run())


def activate_profile(
    database_url: str,
    profile_id: str | UUID,
    *,
    activated_at: datetime = FIXED_NOW,
    dose_generated_through: datetime | None = None,
) -> None:
    watermark = dose_generated_through or activated_at
    execute_write(
        database_url,
        "UPDATE care_profiles SET status = 'active', setup_expires_at = NULL, "
        "activated_at = :activated_at, dose_generated_through = :watermark "
        "WHERE id = CAST(:profile_id AS uuid)",
        activated_at=activated_at,
        watermark=watermark,
        profile_id=str(profile_id),
    )
    execute_write(
        database_url,
        "UPDATE companion_links SET status = 'active', consent_granted_at = :at "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        at=activated_at,
        profile_id=str(profile_id),
    )


def revoke_link(database_url: str, profile_id: str | UUID) -> None:
    execute_write(
        database_url,
        "UPDATE companion_links SET status = 'revoked', consent_revoked_at = :at "
        "WHERE care_profile_id = CAST(:profile_id AS uuid)",
        at=FIXED_NOW,
        profile_id=str(profile_id),
    )


def insert_medication(
    database_url: str,
    profile_id: str | UUID,
    *,
    name: str = "قرص فشار",
    compartment_number: int | None = None,
    status: str = "active",
    created_at: datetime = FIXED_NOW,
) -> UUID:
    medication_id = uuid4()
    execute_write(
        database_url,
        "INSERT INTO medications (id, care_profile_id, name, "
        "compartment_number, status, created_at, updated_at) VALUES "
        "(:id, CAST(:profile_id AS uuid), :name, :compartment, :status, :at, :at)",
        id=medication_id,
        profile_id=str(profile_id),
        name=name,
        compartment=compartment_number,
        status=status,
        at=created_at,
    )
    return medication_id


def insert_schedule(
    database_url: str,
    medication_id: str | UUID,
    *,
    times: list[str] | None = None,
    weekdays: list[int] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    dose_amount: str = "۱ قرص",
    cancelled_at: datetime | None = None,
) -> UUID:
    schedule_id = uuid4()
    execute_write(
        database_url,
        "INSERT INTO schedules (id, medication_id, dose_amount, times, weekdays, "
        "start_date, end_date, cancelled_at, created_at, updated_at) VALUES "
        "(:id, CAST(:medication_id AS uuid), :dose_amount, "
        "CAST(:times AS jsonb), CAST(:weekdays AS jsonb), :start_date, "
        ":end_date, :cancelled_at, :at, :at)",
        id=schedule_id,
        medication_id=str(medication_id),
        dose_amount=dose_amount,
        times=json.dumps(times or ["08:00"]),
        weekdays=json.dumps(weekdays or [1, 2, 3, 4, 5, 6, 7]),
        start_date=start_date or FIXED_NOW.date(),
        end_date=end_date,
        cancelled_at=cancelled_at,
        at=FIXED_NOW,
    )
    return schedule_id


def insert_dose(
    database_url: str,
    *,
    profile_id: str | UUID,
    medication_id: str | UUID,
    schedule_id: str | UUID,
    scheduled_at: datetime,
    status: str = "scheduled",
    local_date: date | None = None,
    local_time: time | None = None,
    window_minutes: int = 60,
    snooze_minutes: int = 15,
    deadline_at: datetime | None = None,
    late_until_at: datetime | None = None,
    confirmation_timing: str | None = None,
    pre_confirm_status: str | None = None,
    confirmed_at: datetime | None = None,
    dose_amount: str = "۱ قرص",
) -> UUID:
    dose_id = uuid4()
    local_date = local_date or scheduled_at.date()
    local_time = local_time or scheduled_at.time().replace(second=0, microsecond=0)
    deadline_at = deadline_at or scheduled_at + timedelta(minutes=window_minutes)
    late_until_at = late_until_at or scheduled_at + timedelta(hours=12)
    execute_write(
        database_url,
        "INSERT INTO dose_events (id, care_profile_id, medication_id, schedule_id, "
        "dose_amount, scheduled_at, scheduled_local_date, scheduled_local_time, "
        "status, confirmation_timing, pre_confirm_status, window_minutes, "
        "snooze_minutes, deadline_at, late_until_at, first_presented_at, "
        "snooze_count, snoozed_until, confirmed_at, created_at, updated_at) VALUES "
        "(:id, CAST(:profile_id AS uuid), CAST(:medication_id AS uuid), "
        "CAST(:schedule_id AS uuid), :dose_amount, :scheduled_at, :local_date, "
        ":local_time, :status, :confirmation_timing, :pre_confirm_status, "
        ":window_minutes, :snooze_minutes, :deadline_at, :late_until_at, NULL, "
        "0, NULL, :confirmed_at, :at, :at)",
        id=dose_id,
        profile_id=str(profile_id),
        medication_id=str(medication_id),
        schedule_id=str(schedule_id),
        dose_amount=dose_amount,
        scheduled_at=scheduled_at,
        local_date=local_date,
        local_time=local_time,
        status=status,
        confirmation_timing=confirmation_timing,
        pre_confirm_status=pre_confirm_status,
        window_minutes=window_minutes,
        snooze_minutes=snooze_minutes,
        deadline_at=deadline_at,
        late_until_at=late_until_at,
        confirmed_at=confirmed_at,
        at=FIXED_NOW,
    )
    return dose_id


def insert_elder_session(
    database_url: str,
    profile_id: str | UUID,
    *,
    now: datetime = FIXED_NOW,
    revoked_at: datetime | None = None,
) -> tuple[UUID, str]:
    session_id = uuid4()
    execute_write(
        database_url,
        "INSERT INTO auth_sessions (id, user_id, care_profile_id, actor_type, "
        "refresh_token_hash, csrf_token_hash, expires_at, revoked_at) VALUES "
        "(:id, NULL, CAST(:profile_id AS uuid), 'elder', :refresh, :csrf, "
        ":expires_at, :revoked_at)",
        id=session_id,
        profile_id=str(profile_id),
        refresh=f"refresh-{uuid4().hex}",
        csrf=f"csrf-{uuid4().hex}",
        expires_at=now + timedelta(days=365),
        revoked_at=revoked_at,
    )
    token = create_access_token(
        session_id=session_id,
        actor_type="elder",
        now=now,
        ttl_seconds=900,
        secret_key=get_settings().secret_key,
    )
    return session_id, token
