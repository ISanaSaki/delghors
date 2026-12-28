from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

FIXED_NOW = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)


async def insert_user(conn: AsyncConnection) -> UUID:
    user_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO users (id, username, display_name, password_hash) "
            "VALUES (:id, :username, 'سارا', 'argon2-hash')"
        ),
        {"id": user_id, "username": f"user-{user_id.hex[:12]}"},
    )
    return user_id


async def insert_profile(
    conn: AsyncConnection,
    user_id: UUID,
    *,
    status: str = "pending_activation",
    elder_display_name: str = "مادر",
    timezone: str = "Asia/Tehran",
    dose_window_minutes: int = 60,
    snooze_minutes: int = 15,
    **overrides: object,
) -> UUID:
    profile_id = uuid4()
    defaults: dict[str, object] = {
        "elder_display_name": elder_display_name,
        "timezone": timezone,
        "dose_window_minutes": dose_window_minutes,
        "snooze_minutes": snooze_minutes,
        "status": status,
    }
    if status == "active":
        defaults.update(
            {
                "setup_expires_at": None,
                "activated_at": FIXED_NOW,
                "dose_generated_through": FIXED_NOW,
            }
        )
    else:
        defaults.update(
            {
                "setup_expires_at": FIXED_NOW + timedelta(days=7),
                "activated_at": None,
                "dose_generated_through": None,
            }
        )
    defaults.update(overrides)
    await conn.execute(
        text(
            "INSERT INTO care_profiles ("
            "id, created_by_user_id, elder_display_name, timezone, "
            "dose_window_minutes, snooze_minutes, status, "
            "setup_expires_at, activated_at, dose_generated_through"
            ") VALUES ("
            ":id, :created_by_user_id, :elder_display_name, :timezone, "
            ":dose_window_minutes, :snooze_minutes, :status, "
            ":setup_expires_at, :activated_at, :dose_generated_through"
            ")"
        ),
        {"id": profile_id, "created_by_user_id": user_id, **defaults},
    )
    return profile_id


async def insert_link(
    conn: AsyncConnection,
    profile_id: UUID,
    user_id: UUID,
    *,
    role: str = "manager",
    status: str = "active",
    is_creator: bool = True,
) -> UUID:
    link_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO companion_links ("
            "id, care_profile_id, user_id, role, status, is_creator"
            ") VALUES (:id, :profile_id, :user_id, :role, :status, :is_creator)"
        ),
        {
            "id": link_id,
            "profile_id": profile_id,
            "user_id": user_id,
            "role": role,
            "status": status,
            "is_creator": is_creator,
        },
    )
    return link_id


async def insert_pill_box(
    conn: AsyncConnection, profile_id: UUID, size: int = 4
) -> UUID:
    box_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO pill_boxes (id, care_profile_id, size) "
            "VALUES (:id, :profile_id, :size)"
        ),
        {"id": box_id, "profile_id": profile_id, "size": size},
    )
    return box_id


async def insert_medication(
    conn: AsyncConnection,
    profile_id: UUID,
    *,
    compartment_number: int | None = 1,
    status: str = "active",
) -> UUID:
    medication_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO medications ("
            "id, care_profile_id, name, compartment_number, status"
            ") VALUES (:id, :profile_id, 'قرص فشار', :compartment, :status)"
        ),
        {
            "id": medication_id,
            "profile_id": profile_id,
            "compartment": compartment_number,
            "status": status,
        },
    )
    return medication_id


async def insert_schedule(conn: AsyncConnection, medication_id: UUID) -> UUID:
    schedule_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO schedules ("
            "id, medication_id, dose_amount, times, weekdays, start_date"
            ") VALUES ("
            ":id, :medication_id, '۱ قرص', CAST(:times AS jsonb), "
            "CAST(:weekdays AS jsonb), :start_date"
            ")"
        ),
        {
            "id": schedule_id,
            "medication_id": medication_id,
            "times": '["08:00"]',
            "weekdays": "[1,2,3,4,5,6,7]",
            "start_date": FIXED_NOW.date(),
        },
    )
    return schedule_id


async def insert_dose(
    conn: AsyncConnection,
    profile_id: UUID,
    medication_id: UUID,
    schedule_id: UUID,
    **overrides: object,
) -> UUID:
    values: dict[str, object] = {
        "id": uuid4(),
        "care_profile_id": profile_id,
        "medication_id": medication_id,
        "schedule_id": schedule_id,
        "dose_amount": "۱ قرص",
        "scheduled_at": FIXED_NOW,
        "scheduled_local_date": FIXED_NOW.date(),
        "scheduled_local_time": time(13, 30),
        "status": "scheduled",
        "confirmation_timing": None,
        "pre_confirm_status": None,
        "window_minutes": 60,
        "snooze_minutes": 15,
        "deadline_at": FIXED_NOW + timedelta(hours=1),
        "late_until_at": FIXED_NOW + timedelta(hours=12),
        "first_presented_at": None,
        "snooze_count": 0,
        "snoozed_until": None,
        "confirmed_at": None,
    }
    values.update(overrides)
    await conn.execute(
        text(
            "INSERT INTO dose_events ("
            "id, care_profile_id, medication_id, schedule_id, dose_amount, "
            "scheduled_at, scheduled_local_date, scheduled_local_time, status, "
            "confirmation_timing, pre_confirm_status, window_minutes, "
            "snooze_minutes, deadline_at, late_until_at, first_presented_at, "
            "snooze_count, snoozed_until, confirmed_at"
            ") VALUES ("
            ":id, :care_profile_id, :medication_id, :schedule_id, :dose_amount, "
            ":scheduled_at, :scheduled_local_date, :scheduled_local_time, "
            ":status, :confirmation_timing, :pre_confirm_status, "
            ":window_minutes, :snooze_minutes, :deadline_at, :late_until_at, "
            ":first_presented_at, :snooze_count, :snoozed_until, :confirmed_at"
            ")"
        ),
        values,
    )
    return UUID(str(values["id"]))


async def insert_session(
    conn: AsyncConnection,
    *,
    actor_type: str,
    user_id: UUID | None,
    care_profile_id: UUID | None,
    revoked_at: datetime | None = None,
    refresh_token_hash: str | None = None,
    csrf_token_hash: str | None = None,
) -> UUID:
    session_id = uuid4()
    await conn.execute(
        text(
            "INSERT INTO auth_sessions ("
            "id, user_id, care_profile_id, actor_type, refresh_token_hash, "
            "csrf_token_hash, expires_at, revoked_at"
            ") VALUES ("
            ":id, :user_id, :care_profile_id, :actor_type, :refresh, "
            ":csrf, :expires_at, :revoked_at"
            ")"
        ),
        {
            "id": session_id,
            "user_id": user_id,
            "care_profile_id": care_profile_id,
            "actor_type": actor_type,
            "refresh": refresh_token_hash or f"refresh-{uuid4().hex}",
            "csrf": csrf_token_hash or f"csrf-{uuid4().hex}",
            "expires_at": FIXED_NOW + timedelta(days=30),
            "revoked_at": revoked_at,
        },
    )
    return session_id
