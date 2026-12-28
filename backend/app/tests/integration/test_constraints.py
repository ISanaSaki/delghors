import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.tests.integration.helpers import (
    FIXED_NOW,
    insert_dose,
    insert_link,
    insert_medication,
    insert_pill_box,
    insert_profile,
    insert_schedule,
    insert_session,
    insert_user,
)


def _scenario(
    database_url: str,
    callback: Callable[[AsyncConnection], Awaitable[None]],
) -> None:
    async def run() -> None:
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as conn:
                await callback(conn)
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_medication_compartment_partial_unique_index(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        profile = await insert_profile(conn, user, status="active")
        other_profile = await insert_profile(conn, user, status="active")
        await insert_medication(conn, profile, compartment_number=1)

        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_medication(conn, profile, compartment_number=1)

        await insert_medication(conn, profile, compartment_number=2)
        await insert_medication(conn, profile, compartment_number=None)
        await insert_medication(conn, profile, compartment_number=None)
        await insert_medication(conn, other_profile, compartment_number=1)

        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_medication(conn, profile, compartment_number=0)
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_medication(conn, profile, compartment_number=7)

    _scenario(database_url, scenario)


def test_dose_event_partial_unique_index_allows_cancelled(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        profile = await insert_profile(conn, user, status="active")
        medication = await insert_medication(conn, profile)
        schedule = await insert_schedule(conn, medication)
        other_schedule = await insert_schedule(conn, medication)

        first_dose = await insert_dose(
            conn, profile, medication, schedule, status="scheduled"
        )

        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_dose(
                    conn, profile, medication, schedule, status="scheduled"
                )

        await insert_dose(conn, profile, medication, schedule, status="cancelled")
        await insert_dose(conn, profile, medication, other_schedule, status="scheduled")

        await conn.execute(
            text("UPDATE dose_events SET status = 'cancelled' WHERE id = :id"),
            {"id": first_dose},
        )
        await insert_dose(conn, profile, medication, schedule, status="scheduled")

    _scenario(database_url, scenario)


def test_care_profile_lifecycle_and_settings_checks(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        await insert_profile(conn, user, status="pending_activation")
        await insert_profile(conn, user, status="active")

        invalid_overrides = [
            {"status": "pending_activation", "setup_expires_at": None},
            {
                "status": "pending_activation",
                "dose_generated_through": FIXED_NOW,
            },
            {"status": "pending_activation", "activated_at": FIXED_NOW},
            {"status": "active", "dose_generated_through": None},
            {
                "status": "active",
                "dose_generated_through": FIXED_NOW - timedelta(seconds=1),
            },
            {
                "status": "active",
                "setup_expires_at": FIXED_NOW + timedelta(days=1),
            },
            {"status": "active", "activated_at": None},
            {"status": "unknown"},
            {"status": "active", "dose_window_minutes": 14},
            {"status": "active", "dose_window_minutes": 241},
            {"status": "active", "snooze_minutes": 4},
            {"status": "active", "snooze_minutes": 61},
            {
                "status": "active",
                "dose_window_minutes": 60,
                "snooze_minutes": 60,
            },
            {"status": "active", "elder_display_name": ""},
        ]
        for overrides in invalid_overrides:
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await insert_profile(
                        conn,
                        user,
                        status=str(overrides.get("status", "pending_activation")),
                        **{
                            key: value
                            for key, value in overrides.items()
                            if key != "status"
                        },
                    )

    _scenario(database_url, scenario)


def test_dose_event_confirmation_and_snooze_checks(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        profile = await insert_profile(conn, user, status="active")
        medication = await insert_medication(conn, profile)
        schedule = await insert_schedule(conn, medication)

        await insert_dose(
            conn,
            profile,
            medication,
            schedule,
            status="confirmed",
            confirmation_timing="on_time",
            confirmed_at=FIXED_NOW,
            pre_confirm_status="scheduled",
        )
        await insert_dose(
            conn,
            profile,
            medication,
            schedule,
            status="confirmed",
            confirmation_timing="late",
            confirmed_at=FIXED_NOW,
            pre_confirm_status="unknown",
            scheduled_at=FIXED_NOW + timedelta(minutes=5),
        )
        await insert_dose(
            conn,
            profile,
            medication,
            schedule,
            snooze_count=1,
            snoozed_until=FIXED_NOW + timedelta(minutes=15),
            scheduled_at=FIXED_NOW + timedelta(minutes=10),
        )

        invalid_cases = [
            {
                "status": "confirmed",
                "confirmation_timing": None,
                "confirmed_at": FIXED_NOW,
                "pre_confirm_status": "scheduled",
            },
            {
                "status": "confirmed",
                "confirmation_timing": "on_time",
                "confirmed_at": None,
                "pre_confirm_status": "scheduled",
            },
            {
                "status": "confirmed",
                "confirmation_timing": "on_time",
                "confirmed_at": FIXED_NOW,
                "pre_confirm_status": None,
            },
            {
                "status": "confirmed",
                "confirmation_timing": "early",
                "confirmed_at": FIXED_NOW,
                "pre_confirm_status": "scheduled",
            },
            {
                "status": "confirmed",
                "confirmation_timing": "on_time",
                "confirmed_at": FIXED_NOW,
                "pre_confirm_status": "confirmed",
            },
            {
                "status": "scheduled",
                "confirmed_at": FIXED_NOW,
            },
            {
                "status": "scheduled",
                "confirmation_timing": "on_time",
            },
            {
                "status": "scheduled",
                "pre_confirm_status": "scheduled",
            },
            {
                "status": "scheduled",
                "snooze_count": 1,
                "snoozed_until": None,
            },
            {
                "status": "scheduled",
                "snooze_count": 0,
                "snoozed_until": FIXED_NOW,
            },
            {
                "status": "scheduled",
                "snooze_count": 2,
                "snoozed_until": FIXED_NOW,
            },
            {
                "status": "skipped",
            },
        ]
        for offset, overrides in enumerate(invalid_cases):
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await insert_dose(
                        conn,
                        profile,
                        medication,
                        schedule,
                        scheduled_at=FIXED_NOW + timedelta(hours=offset + 1),
                        **overrides,
                    )

    _scenario(database_url, scenario)


def test_auth_session_actor_checks_and_one_active_elder(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        profile = await insert_profile(conn, user, status="active")

        await insert_session(
            conn,
            actor_type="companion",
            user_id=user,
            care_profile_id=None,
        )

        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_session(
                    conn,
                    actor_type="companion",
                    user_id=user,
                    care_profile_id=profile,
                )
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_session(
                    conn,
                    actor_type="elder",
                    user_id=user,
                    care_profile_id=profile,
                )
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_session(
                    conn,
                    actor_type="elder",
                    user_id=None,
                    care_profile_id=None,
                )

        shared_hash = "same-refresh-hash"
        await insert_session(
            conn,
            actor_type="elder",
            user_id=None,
            care_profile_id=profile,
            refresh_token_hash=shared_hash,
        )
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_session(
                    conn,
                    actor_type="elder",
                    user_id=None,
                    care_profile_id=profile,
                )

        await conn.execute(
            text(
                "UPDATE auth_sessions SET revoked_at = :now "
                "WHERE care_profile_id = :profile AND actor_type = 'elder'"
            ),
            {"now": FIXED_NOW, "profile": profile},
        )
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await insert_session(
                    conn,
                    actor_type="elder",
                    user_id=None,
                    care_profile_id=profile,
                    refresh_token_hash=shared_hash,
                )
        await insert_session(
            conn,
            actor_type="elder",
            user_id=None,
            care_profile_id=profile,
            refresh_token_hash="replacement-refresh-hash",
        )

    _scenario(database_url, scenario)


def test_draft_profile_delete_cascades_and_keeps_audit(
    database_url: str,
) -> None:
    async def scenario(conn: AsyncConnection) -> None:
        user = await insert_user(conn)
        profile = await insert_profile(conn, user, status="pending_activation")
        await insert_link(conn, profile, user, status="setup")
        await insert_pill_box(conn, profile)
        medication = await insert_medication(conn, profile)
        schedule = await insert_schedule(conn, medication)
        await insert_dose(conn, profile, medication, schedule, status="scheduled")
        await insert_session(
            conn,
            actor_type="elder",
            user_id=None,
            care_profile_id=profile,
        )
        challenge_id = "00000000-0000-4000-8000-000000000001"
        await conn.execute(
            text(
                "INSERT INTO elder_login_challenges ("
                "id, care_profile_id, created_by_user_id, code_hash, expires_at"
                ") VALUES (:id, :profile, :user, 'hash', :expires_at)"
            ),
            {
                "id": challenge_id,
                "profile": profile,
                "user": user,
                "expires_at": FIXED_NOW + timedelta(minutes=5),
            },
        )
        await conn.execute(
            text(
                "INSERT INTO appointments ("
                "id, care_profile_id, doctor_name, starts_at"
                ") VALUES (:id, :profile, 'دکتر', :starts_at)"
            ),
            {
                "id": "00000000-0000-4000-8000-000000000002",
                "profile": profile,
                "starts_at": FIXED_NOW + timedelta(days=1),
            },
        )
        audit_id = "00000000-0000-4000-8000-000000000003"
        await conn.execute(
            text(
                "INSERT INTO audit_logs ("
                "id, actor_type, care_profile_id, action"
                ") VALUES (:id, 'system', :profile, 'profile.draft_created')"
            ),
            {"id": audit_id, "profile": profile},
        )

        await conn.execute(
            text("DELETE FROM care_profiles WHERE id = :profile"),
            {"profile": profile},
        )

        for table in (
            "companion_links",
            "pill_boxes",
            "medications",
            "dose_events",
            "auth_sessions",
            "elder_login_challenges",
            "appointments",
        ):
            count = await conn.scalar(
                text(f"SELECT count(*) FROM {table} WHERE care_profile_id = :profile"),
                {"profile": profile},
            )
            assert count == 0, table
        schedule_count = await conn.scalar(text("SELECT count(*) FROM schedules"))
        assert schedule_count == 0

        audit = await conn.execute(
            text("SELECT care_profile_id, meta FROM audit_logs WHERE id = :id"),
            {"id": audit_id},
        )
        row = audit.one()
        assert row.care_profile_id == profile
        assert row.meta == {}

    _scenario(database_url, scenario)
