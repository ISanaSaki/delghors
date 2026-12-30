from datetime import datetime, timedelta
from typing import NoReturn
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.timezones import get_timezone, local_day_bounds_utc
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles.models import CareProfile
from app.modules.doses import generation
from app.modules.doses import repository as doses_repo
from app.modules.doses.models import DoseEvent
from app.modules.doses.schemas import DoseResponse
from app.modules.medications.models import Medication
from app.modules.medications.schemas import MedicationRef

_MESSAGES = {
    "forbidden": "اجازه‌ی این کار را ندارید.",
    "profile_not_active": "این پروفایل هنوز فعال نشده است.",
    "dose_not_found": "دوز پیدا نشد.",
    "dose_not_due": "زمان این یادآور هنوز نرسیده است.",
    "dose_snoozed": "زمان یادآور به تعویق افتاده است.",
    "deadline_passed": "مهلت این یادآور به پایان رسیده است.",
    "dose_not_scheduled": "این یادآور در وضعیت قابل نمایش نیست.",
    "snooze_already_used": "برای این یادآور قبلاً از گزینه‌ی بعداً استفاده شده است.",
    "snooze_too_late": "زمان کافی برای به تعویق انداختن این یادآور باقی نمانده است.",
    "dose_cancelled": "این یادآور لغو شده است.",
    "late_window_closed": "مهلت ثبت تأیید این یادآور به پایان رسیده است.",
    "dose_not_confirmed": "این یادآور تأییدشده‌ای برای برگرداندن ندارد.",
    "undo_window_closed": "مهلت برگرداندن تأیید به پایان رسیده است.",
}


def _error(code: str, status_code: int = 409) -> AppError:
    return AppError(status_code, code, _MESSAGES[code])


async def _prepare_action(
    db: AsyncSession, auth: AuthContext, *, now: datetime
) -> CareProfile:
    if auth.actor_type != "elder":
        raise _error("forbidden", 403)
    if auth.profile is None:
        raise AppError(401, "unauthorized", "برای این کار باید دوباره وارد شوید.")
    if auth.session_stage != "full":
        raise _error("profile_not_active")

    profile = await care_repo.get_profile_for_update(db, auth.profile.id)
    if profile is None or profile.status != "active":
        raise _error("profile_not_active")
    await generation.run_generation_profile(db, profile, now=now)
    await doses_repo.resolve_overdue_for_profile(db, profile.id, now=now)
    return profile


async def _reject(db: AsyncSession, code: str, *, status_code: int = 409) -> NoReturn:
    await db.commit()
    raise _error(code, status_code)


async def _action_event(
    db: AsyncSession,
    auth: AuthContext,
    event_id: UUID,
    *,
    now: datetime,
) -> tuple[CareProfile, DoseEvent]:
    profile = await _prepare_action(db, auth, now=now)
    event = await doses_repo.get_event_for_profile(
        db, profile.id, event_id, for_update=True
    )
    if event is None:
        await _reject(db, "dose_not_found", status_code=404)
    return profile, event


async def _dose_response(
    db: AsyncSession,
    profile: CareProfile,
    event: DoseEvent,
    *,
    now: datetime,
) -> DoseResponse:
    medication = await db.get(Medication, event.medication_id)
    if medication is None:
        raise AppError(404, "not_found", "مورد درخواستی پیدا نشد.")

    tz = get_timezone(profile.timezone)
    today = now.astimezone(tz).date()
    day_start, next_day_start = local_day_bounds_utc(today, tz)
    confirmed_events = await doses_repo.confirmed_events_in_range(
        db, profile.id, start=day_start, end=next_day_start
    )
    confirmed_times = sorted(
        confirmed_at
        for medication_id, confirmed_at in confirmed_events
        if medication_id == event.medication_id
    )
    return build_dose_response(event, medication, confirmed_times, now=now)


def build_dose_response(
    event: DoseEvent,
    medication: Medication,
    confirmed_times: list[datetime],
    *,
    now: datetime,
) -> DoseResponse:
    can_confirm = (
        event.status == "scheduled" and event.scheduled_at <= now < event.deadline_at
    )
    can_confirm_late = (
        event.status in ("unconfirmed", "unknown") and now <= event.late_until_at
    )
    can_snooze = (
        event.status == "scheduled"
        and event.scheduled_at <= now < event.deadline_at
        and event.snooze_count == 0
        and now + timedelta(minutes=event.snooze_minutes) < event.deadline_at
    )
    can_undo_confirm = (
        event.status == "confirmed"
        and event.confirmed_at is not None
        and now <= event.confirmed_at + timedelta(minutes=2)
    )

    return DoseResponse(
        id=event.id,
        medication=MedicationRef(id=medication.id, name=medication.name),
        schedule_id=event.schedule_id,
        dose_amount=event.dose_amount,
        compartment_number=(
            medication.compartment_number if medication.status == "active" else None
        ),
        scheduled_at=event.scheduled_at,
        scheduled_local_date=event.scheduled_local_date,
        scheduled_local_time=event.scheduled_local_time,
        status=event.status,
        confirmation_timing=event.confirmation_timing,
        confirmed_at=event.confirmed_at,
        first_presented_at=event.first_presented_at,
        deadline_at=event.deadline_at,
        late_until_at=event.late_until_at,
        snooze_count=event.snooze_count,
        snoozed_until=event.snoozed_until,
        can_confirm=can_confirm,
        can_confirm_late=can_confirm_late,
        can_snooze=can_snooze,
        can_undo_confirm=can_undo_confirm,
        undo_until=(
            event.confirmed_at + timedelta(minutes=2)
            if event.status == "confirmed" and event.confirmed_at is not None
            else None
        ),
        confirmed_times_today=confirmed_times,
    )


async def present_dose(
    db: AsyncSession,
    *,
    dose_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> DoseResponse:
    profile, event = await _action_event(db, auth, dose_id, now=now)
    if event.status == "scheduled" and now < event.scheduled_at:
        await _reject(db, "dose_not_due")
    if (
        event.status in ("scheduled", "unconfirmed", "unknown")
        and now >= event.deadline_at
    ):
        await _reject(db, "deadline_passed")
    if (
        event.status == "scheduled"
        and event.snoozed_until is not None
        and now < event.snoozed_until
    ):
        await _reject(db, "dose_snoozed")
    if event.status != "scheduled":
        await _reject(db, "dose_not_scheduled")

    if event.first_presented_at is None:
        event.first_presented_at = now
        set_updated_at(event, now)
    await db.flush()
    response = await _dose_response(db, profile, event, now=now)
    await db.commit()
    return response


async def snooze_dose(
    db: AsyncSession,
    *,
    dose_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> DoseResponse:
    profile, event = await _action_event(db, auth, dose_id, now=now)
    if event.snooze_count > 0:
        await _reject(db, "snooze_already_used")
    if now + timedelta(minutes=event.snooze_minutes) >= event.deadline_at:
        await _reject(db, "snooze_too_late")
    if now < event.scheduled_at:
        await _reject(db, "dose_not_due")
    if (
        event.status == "scheduled"
        and event.snoozed_until is not None
        and now < event.snoozed_until
    ):
        await _reject(db, "dose_snoozed")
    if (
        event.status in ("scheduled", "unconfirmed", "unknown")
        and now >= event.deadline_at
    ):
        await _reject(db, "deadline_passed")
    if event.status != "scheduled":
        await _reject(db, "dose_not_scheduled")

    event.snooze_count = 1
    event.snoozed_until = now + timedelta(minutes=event.snooze_minutes)
    set_updated_at(event, now)
    audit_service.write_audit(
        db,
        actor_type="elder",
        actor_id=auth.session.id,
        action="dose.snoozed",
        care_profile_id=profile.id,
        target_type="dose_event",
        target_id=event.id,
        created_at=now,
    )
    await db.flush()
    response = await _dose_response(db, profile, event, now=now)
    await db.commit()
    return response


async def confirm_dose(
    db: AsyncSession,
    *,
    dose_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> DoseResponse:
    profile, event = await _action_event(db, auth, dose_id, now=now)
    if event.status == "cancelled":
        await _reject(db, "dose_cancelled")
    if event.status == "confirmed":
        response = await _dose_response(db, profile, event, now=now)
        await db.commit()
        return response
    if now < event.scheduled_at:
        await _reject(db, "dose_not_due")
    if now > event.late_until_at:
        await _reject(db, "late_window_closed")

    if now < event.deadline_at:
        if event.status not in ("scheduled", "unconfirmed", "unknown"):
            await _reject(db, "dose_not_scheduled")
        timing = "on_time"
    else:
        if event.status not in ("unconfirmed", "unknown"):
            await _reject(db, "dose_not_scheduled")
        timing = "late"

    event.pre_confirm_status = event.status
    event.status = "confirmed"
    event.confirmation_timing = timing
    event.confirmed_at = now
    set_updated_at(event, now)
    audit_service.write_audit(
        db,
        actor_type="elder",
        actor_id=auth.session.id,
        action="dose.confirmed",
        care_profile_id=profile.id,
        target_type="dose_event",
        target_id=event.id,
        meta={"confirmation_timing": timing},
        created_at=now,
    )
    await db.flush()
    response = await _dose_response(db, profile, event, now=now)
    await db.commit()
    return response


async def undo_confirm_dose(
    db: AsyncSession,
    *,
    dose_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> DoseResponse:
    profile, event = await _action_event(db, auth, dose_id, now=now)
    if event.status != "confirmed" or event.confirmed_at is None:
        await _reject(db, "dose_not_confirmed")
    if now > event.confirmed_at + timedelta(minutes=2):
        await _reject(db, "undo_window_closed")

    original_timing = event.confirmation_timing
    restored_status = event.pre_confirm_status
    if restored_status is None or original_timing is None:
        raise AppError(500, "internal_error", "خطای داخلی سرور.")
    if restored_status == "scheduled" and now >= event.deadline_at:
        restored_status = (
            "unconfirmed" if event.first_presented_at is not None else "unknown"
        )

    event.status = restored_status
    event.confirmation_timing = None
    event.confirmed_at = None
    event.pre_confirm_status = None
    set_updated_at(event, now)
    audit_service.write_audit(
        db,
        actor_type="elder",
        actor_id=auth.session.id,
        action="dose.confirm_undone",
        care_profile_id=profile.id,
        target_type="dose_event",
        target_id=event.id,
        meta={
            "confirmation_timing": original_timing,
            "restored_status": restored_status,
        },
        created_at=now,
    )
    await db.flush()
    response = await _dose_response(db, profile, event, now=now)
    await db.commit()
    return response
