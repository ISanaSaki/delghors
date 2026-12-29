from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.serialization import to_utc_z
from app.core.timezones import (
    get_timezone,
    horizon_end_utc,
    late_until_utc,
    local_datetime_to_utc,
    local_day_bounds_utc,
)
from app.db.mixins import set_updated_at
from app.modules.care_profiles.models import CareProfile
from app.modules.doses import repository as doses_repo
from app.modules.medications import service as medications_service
from app.modules.medications.models import Medication, Schedule


def _parse_local_time(value: str) -> time:
    hour_text, minute_text = value.split(":", 1)
    return time(int(hour_text), int(minute_text))


def iter_occurrences(
    schedule: Schedule,
    tz: ZoneInfo,
    start_utc: datetime,
    end_utc: datetime,
    *,
    include_end: bool = True,
) -> list[tuple[datetime, date, time]]:
    """Return matching occurrences in UTC for the given instant range."""
    if end_utc < start_utc or (end_utc == start_utc and not include_end):
        return []
    first_date = max(schedule.start_date, start_utc.astimezone(tz).date())
    last_date = end_utc.astimezone(tz).date()
    if schedule.end_date is not None:
        last_date = min(last_date, schedule.end_date)
    if last_date < first_date:
        return []

    weekdays = set(schedule.weekdays)
    local_times = sorted(_parse_local_time(value) for value in schedule.times)
    occurrences: list[tuple[datetime, date, time]] = []
    current = first_date
    while current <= last_date:
        if current.isoweekday() in weekdays:
            for local_time in local_times:
                naive_local = datetime.combine(current, local_time)
                instant = local_datetime_to_utc(naive_local, tz)
                if instant is None:
                    continue
                if instant <= start_utc:
                    continue
                if instant > end_utc or (instant == end_utc and not include_end):
                    continue
                occurrences.append((instant, current, local_time))
        current += timedelta(days=1)
    occurrences.sort(key=lambda item: item[0])
    return occurrences


def _event_row(
    profile: CareProfile,
    medication_id: UUID,
    schedule: Schedule,
    *,
    scheduled_at: datetime,
    local_date: date,
    local_time: time,
    status: str,
    now: datetime,
    tz: ZoneInfo,
) -> dict[str, Any]:
    window_minutes = profile.dose_window_minutes
    snooze_minutes = profile.snooze_minutes
    deadline_at = scheduled_at + timedelta(minutes=window_minutes)
    return {
        "id": uuid4(),
        "care_profile_id": profile.id,
        "medication_id": medication_id,
        "schedule_id": schedule.id,
        "dose_amount": schedule.dose_amount,
        "scheduled_at": scheduled_at,
        "scheduled_local_date": local_date,
        "scheduled_local_time": local_time,
        "status": status,
        "confirmation_timing": None,
        "pre_confirm_status": None,
        "window_minutes": window_minutes,
        "snooze_minutes": snooze_minutes,
        "deadline_at": deadline_at,
        "late_until_at": late_until_utc(deadline_at, tz),
        "first_presented_at": None,
        "snooze_count": 0,
        "snoozed_until": None,
        "confirmed_at": None,
        "created_at": now,
        "updated_at": now,
    }


async def _advance_watermark(
    db: AsyncSession, profile: CareProfile, *, now: datetime
) -> None:
    current = profile.dose_generated_through
    if current is not None and current >= now:
        return
    await db.execute(
        update(CareProfile)
        .where(CareProfile.id == profile.id)
        .values(
            dose_generated_through=now,
            updated_at=CareProfile.updated_at,
        )
        .execution_options(synchronize_session=False)
    )
    set_committed_value(profile, "dose_generated_through", now)


async def catch_up_profile(
    db: AsyncSession,
    profile: CareProfile,
    *,
    now: datetime,
    tz: ZoneInfo | None = None,
) -> None:
    """Create unknown events for missed occurrences through now."""
    active_tz = tz or get_timezone(profile.timezone)
    watermark = profile.dose_generated_through
    if watermark is None:
        watermark = profile.activated_at or now
    if now > watermark:
        rows: list[dict[str, Any]] = []
        schedules = await medications_service.active_schedules_for_profile(
            db, profile.id
        )
        for medication, schedule in schedules:
            for instant, local_date, local_time in iter_occurrences(
                schedule, active_tz, watermark, now
            ):
                rows.append(
                    _event_row(
                        profile,
                        medication.id,
                        schedule,
                        scheduled_at=instant,
                        local_date=local_date,
                        local_time=local_time,
                        status="unknown",
                        now=now,
                        tz=active_tz,
                    )
                )
        await doses_repo.insert_events_no_conflict(db, rows)
    await _advance_watermark(db, profile, now=now)


async def generate_future_profile(
    db: AsyncSession,
    profile: CareProfile,
    *,
    now: datetime,
    tz: ZoneInfo | None = None,
) -> None:
    """Create scheduled events for occurrences in (now, horizon_end]."""
    active_tz = tz or get_timezone(profile.timezone)
    horizon_end = horizon_end_utc(now, active_tz)
    if horizon_end <= now:
        return
    rows: list[dict[str, Any]] = []
    schedules = await medications_service.active_schedules_for_profile(db, profile.id)
    for medication, schedule in schedules:
        for instant, local_date, local_time in iter_occurrences(
            schedule, active_tz, now, horizon_end
        ):
            rows.append(
                _event_row(
                    profile,
                    medication.id,
                    schedule,
                    scheduled_at=instant,
                    local_date=local_date,
                    local_time=local_time,
                    status="scheduled",
                    now=now,
                    tz=active_tz,
                )
            )
    await doses_repo.insert_events_no_conflict(db, rows)


async def run_generation_profile(
    db: AsyncSession, profile: CareProfile, *, now: datetime
) -> None:
    """Run catch-up and future generation for an active, locked profile."""
    if profile.status != "active":
        return
    tz = get_timezone(profile.timezone)
    await catch_up_profile(db, profile, now=now, tz=tz)
    await generate_future_profile(db, profile, now=now, tz=tz)


async def refresh_future_snapshots(
    db: AsyncSession, profile: CareProfile, *, now: datetime
) -> None:
    """Recompute snapshots on untouched future scheduled events."""
    tz = get_timezone(profile.timezone)
    events = await doses_repo.list_future_scheduled(db, profile.id, now=now)
    for event in events:
        event.window_minutes = profile.dose_window_minutes
        event.snooze_minutes = profile.snooze_minutes
        event.deadline_at = event.scheduled_at + timedelta(
            minutes=profile.dose_window_minutes
        )
        event.late_until_at = late_until_utc(event.deadline_at, tz)
        set_updated_at(event, now)


async def duplicate_today_medications(
    db: AsyncSession,
    profile: CareProfile,
    *,
    new_timezone: str,
    now: datetime,
    schedule_overrides: dict[UUID, Schedule] | None = None,
    schedule_additions: list[tuple[Medication, Schedule]] | None = None,
) -> list[dict[str, Any]]:
    """Return medications for the C7 same-day duplicate warning, if any."""
    tz = get_timezone(new_timezone)
    today = now.astimezone(tz).date()
    _day_start, next_day_start = local_day_bounds_utc(today, tz)
    occurrence_end = next_day_start - timedelta(microseconds=1)

    schedules = await medications_service.active_schedules_for_profile(db, profile.id)
    if schedule_overrides:
        schedules = [
            (medication, schedule_overrides.get(schedule.id, schedule))
            for medication, schedule in schedules
        ]
    if schedule_additions:
        schedules.extend(schedule_additions)
    medications_by_id = {medication.id: medication for medication, _ in schedules}
    candidates: dict[UUID, set[datetime]] = defaultdict(set)
    for medication, schedule in schedules:
        for instant, local_date, _local_time in iter_occurrences(
            schedule, tz, now, occurrence_end
        ):
            if local_date == today:
                candidates[medication.id].add(instant.astimezone(UTC))
    if not candidates:
        return []

    existing_keys = await doses_repo.non_cancelled_event_keys(
        db, profile.id, start=now, end=next_day_start
    )
    new_medication_ids = {
        medication_id
        for medication_id, instants in candidates.items()
        if any((medication_id, instant) not in existing_keys for instant in instants)
    }
    if not new_medication_ids:
        return []

    confirmed = await doses_repo.confirmed_events_in_range(
        db, profile.id, start=_day_start, end=next_day_start
    )
    confirmed_by_medication: dict[UUID, list[datetime]] = defaultdict(list)
    for medication_id, confirmed_at in confirmed:
        if medication_id in new_medication_ids:
            confirmed_by_medication[medication_id].append(confirmed_at)

    medications: list[dict[str, Any]] = []
    for medication_id, confirmed_times in confirmed_by_medication.items():
        medication = medications_by_id[medication_id]
        medications.append(
            {
                "medication_id": str(medication.id),
                "medication_name": medication.name,
                "confirmed_times": [
                    to_utc_z(value) for value in sorted(confirmed_times)
                ],
            }
        )
    medications.sort(key=lambda item: (item["medication_name"], item["medication_id"]))
    return medications
