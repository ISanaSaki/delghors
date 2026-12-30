from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles import service as care_profiles_service
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.models import CareProfile, CompanionLink
from app.modules.doses import generation as doses_generation
from app.modules.medications import repository as medications_repo
from app.modules.medications.models import Medication, Schedule
from app.modules.medications.schemas import (
    MedicationCreateRequest,
    MedicationResponse,
    MedicationUpdateRequest,
    PaginatedMedications,
    PaginatedSchedules,
    PaginationMeta,
    ScheduleCreateRequest,
    ScheduleResponse,
    ScheduleUpdateRequest,
)
from app.modules.pillbox import service as pillbox_service

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_MEDICATION_NOT_FOUND_MESSAGE = "دارو پیدا نشد."
_MEDICATION_ARCHIVED_MESSAGE = "داروی بایگانی‌شده قابل ویرایش نیست."
_SCHEDULE_CANCELLED_MESSAGE = "برنامه‌ی لغوشده قابل ویرایش نیست."
_DUPLICATE_SCHEDULE_MESSAGE = "این برنامه با یک برنامه‌ی دیگر هم‌پوشانی دارد."
_DUPLICATE_TODAY_MESSAGE = (
    "برای برخی داروها امروز نوبت ثبت شده است و این تغییر یک نوبت دیگر "
    "امروز اضافه می‌کند."
)
_INVALID_DATE_RANGE_MESSAGE = "تاریخ پایان باید برابر یا بعد از تاریخ شروع باشد."


def _not_found() -> AppError:
    return AppError(404, "not_found", _NOT_FOUND_MESSAGE)


def _medication_not_found() -> AppError:
    return AppError(404, "medication_not_found", _MEDICATION_NOT_FOUND_MESSAGE)


def _forbidden() -> AppError:
    return AppError(403, "forbidden", _FORBIDDEN_MESSAGE)


def _profile_not_active() -> AppError:
    return AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)


def _date_range_error() -> AppError:
    return AppError(
        422,
        "validation_error",
        "اطلاعات واردشده معتبر نیست.",
        details=[
            {
                "field": "end_date",
                "code": "invalid_date_range",
                "message": _INVALID_DATE_RANGE_MESSAGE,
            }
        ],
    )


async def active_medications_for_profile(
    db: AsyncSession, profile_id: UUID
) -> list[Medication]:
    return await medications_repo.list_active_for_profile(db, profile_id)


async def lock_active_medications(
    db: AsyncSession, profile_id: UUID
) -> list[Medication]:
    return await medications_repo.lock_active_for_profile(db, profile_id)


async def active_schedules_for_profile(
    db: AsyncSession, profile_id: UUID
) -> list[tuple[Medication, Schedule]]:
    return await medications_repo.list_active_schedules_for_profile(db, profile_id)


async def active_schedules_for_profiles(
    db: AsyncSession, profile_ids: list[UUID]
) -> list[tuple[Medication, Schedule]]:
    return await medications_repo.list_active_schedules_for_profiles(db, profile_ids)


async def _profile_context(
    db: AsyncSession,
    profile_id: UUID,
    *,
    auth: AuthContext,
    now: datetime,
    write: bool,
) -> tuple[CareProfile, CompanionLink | None]:
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    if profile is None:
        raise _not_found()

    link: CompanionLink | None = None

    async def verify_access(*, lock_link: bool = False) -> None:
        nonlocal link
        if auth.actor_type == "elder":
            if auth.profile is None or auth.profile.id != profile_id:
                raise _not_found()
            if profile.status == "pending_activation":
                raise _profile_not_active()
            if write:
                raise _forbidden()
            return
        if auth.actor_type != "companion" or auth.user is None:
            raise _forbidden()
        link = await care_repo.get_link_for_user(
            db, profile_id, auth.user.id, for_update=lock_link
        )
        if link is None or not care_profiles_service.link_matches_profile(
            profile, link
        ):
            raise _not_found()
        if write and profile.status == "active" and link.role != "manager":
            raise _forbidden()

    await verify_access()
    if write:
        locked_profile = await care_repo.get_profile_for_update(db, profile_id)
        if locked_profile is None:
            raise _not_found()
        profile = locked_profile
        await verify_access(lock_link=True)
    return profile, link


async def _get_medication(
    db: AsyncSession,
    profile_id: UUID,
    medication_id: UUID,
    *,
    for_update: bool = False,
) -> Medication:
    medication = await medications_repo.get_medication_for_profile(
        db, profile_id, medication_id, for_update=for_update
    )
    if medication is None:
        raise _medication_not_found()
    return medication


def _medication_response(medication: Medication) -> MedicationResponse:
    return MedicationResponse.model_validate(medication, from_attributes=True)


def _schedule_response(schedule: Schedule) -> ScheduleResponse:
    return ScheduleResponse.model_validate(schedule, from_attributes=True)


async def list_medications(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    status_filter: str,
    limit: int,
    offset: int,
    now: datetime,
) -> PaginatedMedications:
    await _profile_context(db, profile_id, auth=auth, now=now, write=False)
    rows, total = await medications_repo.list_medications_for_profile(
        db,
        profile_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    await db.commit()
    return PaginatedMedications(
        items=[_medication_response(row) for row in rows],
        meta=PaginationMeta(limit=limit, offset=offset, total=total),
    )


async def get_medication(
    db: AsyncSession,
    *,
    profile_id: UUID,
    medication_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> MedicationResponse:
    await _profile_context(db, profile_id, auth=auth, now=now, write=False)
    medication = await _get_medication(db, profile_id, medication_id)
    await db.commit()
    return _medication_response(medication)


async def create_medication(
    db: AsyncSession,
    *,
    profile_id: UUID,
    payload: MedicationCreateRequest,
    auth: AuthContext,
    now: datetime,
) -> MedicationResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    medication = Medication(
        id=uuid4(),
        care_profile_id=profile.id,
        name=payload.name,
        notes=payload.notes,
        compartment_number=None,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(medication)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="medication.created",
        care_profile_id=profile.id,
        target_type="medication",
        target_id=medication.id,
        created_at=now,
    )
    await db.commit()
    return _medication_response(medication)


async def update_medication(
    db: AsyncSession,
    *,
    profile_id: UUID,
    medication_id: UUID,
    payload: MedicationUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> MedicationResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    medication = await _get_medication(db, profile.id, medication_id, for_update=True)
    if medication.status == "archived":
        raise AppError(409, "medication_archived", _MEDICATION_ARCHIVED_MESSAGE)
    updates = payload.model_dump(exclude_unset=True)
    changed = any(getattr(medication, key) != value for key, value in updates.items())
    if changed:
        for key, value in updates.items():
            setattr(medication, key, value)
        set_updated_at(medication, now)
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=auth.user.id,
            action="medication.updated",
            care_profile_id=profile.id,
            target_type="medication",
            target_id=medication.id,
            created_at=now,
        )
    await db.commit()
    return _medication_response(medication)


async def archive_medication(
    db: AsyncSession,
    *,
    profile_id: UUID,
    medication_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> MedicationResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    medication = await _get_medication(db, profile.id, medication_id, for_update=True)
    if medication.status == "archived":
        await db.commit()
        return _medication_response(medication)

    if profile.status == "active":
        await doses_generation.catch_up_profile(db, profile, now=now)
    had_compartment = medication.compartment_number is not None
    medication.status = "archived"
    medication.compartment_number = None
    set_updated_at(medication, now)
    await medications_repo.cancel_schedules_for_medication(db, medication.id, now=now)
    await medications_repo.cancel_future_scheduled_for_medication(
        db, medication.id, now=now
    )
    if profile.status == "active":
        if had_compartment:
            box_id = await pillbox_service.mark_layout_changed(db, profile.id, now=now)
            audit_service.write_audit(
                db,
                actor_type="companion",
                actor_id=auth.user.id,
                action="pill_box.layout_changed",
                care_profile_id=profile.id,
                target_type="pill_box",
                target_id=box_id,
                created_at=now,
            )
        await db.flush()
        await doses_generation.generate_future_profile(db, profile, now=now)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="medication.archived",
        care_profile_id=profile.id,
        target_type="medication",
        target_id=medication.id,
        created_at=now,
    )
    await db.commit()
    return _medication_response(medication)


async def list_schedules(
    db: AsyncSession,
    *,
    profile_id: UUID,
    medication_id: UUID | None,
    include_cancelled: bool,
    limit: int,
    offset: int,
    auth: AuthContext,
    now: datetime,
) -> PaginatedSchedules:
    await _profile_context(db, profile_id, auth=auth, now=now, write=False)
    if medication_id is not None:
        await _get_medication(db, profile_id, medication_id)
    rows, total = await medications_repo.list_schedules_for_profile(
        db,
        profile_id,
        medication_id=medication_id,
        include_cancelled=include_cancelled,
        limit=limit,
        offset=offset,
    )
    await db.commit()
    return PaginatedSchedules(
        items=[_schedule_response(row) for row in rows],
        meta=PaginationMeta(limit=limit, offset=offset, total=total),
    )


def _schedules_conflict(first: Schedule, second: Schedule) -> bool:
    shared_weekdays = set(first.weekdays).intersection(second.weekdays)
    if not shared_weekdays or not set(first.times).intersection(second.times):
        return False

    common_start = max(first.start_date, second.start_date)
    ends = [end for end in (first.end_date, second.end_date) if end is not None]
    common_end = min(ends) if ends else None
    if common_end is not None and common_start > common_end:
        return False
    days_until_shared_weekday = min(
        (weekday - common_start.isoweekday()) % 7 for weekday in shared_weekdays
    )
    first_common_date = common_start + timedelta(days=days_until_shared_weekday)
    return common_end is None or first_common_date <= common_end


async def _conflicting_schedule_ids(
    db: AsyncSession,
    medication_id: UUID,
    candidate: Schedule,
    *,
    exclude_schedule_id: UUID | None = None,
) -> list[UUID]:
    schedules = await medications_repo.list_non_cancelled_schedules_for_medication(
        db, medication_id, exclude_schedule_id=exclude_schedule_id
    )
    return sorted(
        (
            schedule.id
            for schedule in schedules
            if _schedules_conflict(candidate, schedule)
        ),
        key=str,
    )


async def _today_warning(
    db: AsyncSession,
    profile: CareProfile,
    medication: Medication,
    candidate: Schedule,
    *,
    now: datetime,
    confirm: bool,
    is_update: bool = False,
) -> bool:
    if profile.status != "active":
        return False
    warnings = await doses_generation.duplicate_today_medications(
        db,
        profile,
        new_timezone=profile.timezone,
        now=now,
        schedule_overrides={candidate.id: candidate} if is_update else None,
        schedule_additions=None if is_update else [(medication, candidate)],
    )
    if warnings and not confirm:
        await db.rollback()
        raise AppError(
            409,
            "duplicate_today_warning",
            _DUPLICATE_TODAY_MESSAGE,
            details={"medications": warnings},
        )
    return bool(warnings)


async def create_schedule(
    db: AsyncSession,
    *,
    profile_id: UUID,
    medication_id: UUID,
    payload: ScheduleCreateRequest,
    auth: AuthContext,
    now: datetime,
) -> ScheduleResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    medication = await _get_medication(db, profile.id, medication_id, for_update=True)
    if medication.status == "archived":
        raise AppError(409, "medication_archived", _MEDICATION_ARCHIVED_MESSAGE)

    candidate = Schedule(
        id=uuid4(),
        medication_id=medication.id,
        dose_amount=payload.dose_amount,
        times=payload.times,
        weekdays=payload.weekdays,
        start_date=payload.start_date,
        end_date=payload.end_date,
        cancelled_at=None,
        created_at=now,
        updated_at=now,
    )
    if profile.status == "active":
        await doses_generation.catch_up_profile(db, profile, now=now)
    conflicts = await _conflicting_schedule_ids(db, medication.id, candidate)
    if conflicts:
        await db.rollback()
        raise AppError(
            409,
            "duplicate_schedule",
            _DUPLICATE_SCHEDULE_MESSAGE,
            details={"conflicting_schedule_ids": [str(item) for item in conflicts]},
        )
    warning_applied = await _today_warning(
        db,
        profile,
        medication,
        candidate,
        now=now,
        confirm=payload.confirm_duplicate_today,
    )

    db.add(candidate)
    await db.flush()
    if profile.status == "active":
        await doses_generation.generate_future_profile(db, profile, now=now)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="schedule.created",
        care_profile_id=profile.id,
        target_type="schedule",
        target_id=candidate.id,
        meta={"duplicate_today_acknowledged": True} if warning_applied else {},
        created_at=now,
    )
    await db.commit()
    return _schedule_response(candidate)


async def update_schedule(
    db: AsyncSession,
    *,
    profile_id: UUID,
    schedule_id: UUID,
    payload: ScheduleUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> ScheduleResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    schedule = await medications_repo.get_schedule_for_profile(
        db, profile.id, schedule_id, for_update=True
    )
    if schedule is None:
        raise _not_found()
    medication = await _get_medication(
        db, profile.id, schedule.medication_id, for_update=True
    )
    if schedule.cancelled_at is not None:
        raise AppError(409, "schedule_cancelled", _SCHEDULE_CANCELLED_MESSAGE)
    if medication.status == "archived":
        raise AppError(409, "medication_archived", _MEDICATION_ARCHIVED_MESSAGE)

    updates = {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if key != "confirm_duplicate_today"
    }
    candidate_values = {
        "dose_amount": schedule.dose_amount,
        "times": schedule.times,
        "weekdays": schedule.weekdays,
        "start_date": schedule.start_date,
        "end_date": schedule.end_date,
    }
    candidate_values.update(updates)
    if candidate_values["end_date"] is not None and (
        candidate_values["end_date"] < candidate_values["start_date"]
    ):
        raise _date_range_error()
    changed = any(getattr(schedule, key) != value for key, value in updates.items())
    if not changed:
        await db.commit()
        return _schedule_response(schedule)

    candidate = Schedule(
        id=schedule.id,
        medication_id=medication.id,
        **candidate_values,
        cancelled_at=None,
        created_at=schedule.created_at,
        updated_at=now,
    )
    if profile.status == "active":
        await doses_generation.catch_up_profile(db, profile, now=now)
    conflicts = await _conflicting_schedule_ids(
        db, medication.id, candidate, exclude_schedule_id=schedule.id
    )
    if conflicts:
        await db.rollback()
        raise AppError(
            409,
            "duplicate_schedule",
            _DUPLICATE_SCHEDULE_MESSAGE,
            details={"conflicting_schedule_ids": [str(item) for item in conflicts]},
        )
    warning_applied = await _today_warning(
        db,
        profile,
        medication,
        candidate,
        now=now,
        confirm=payload.confirm_duplicate_today,
        is_update=True,
    )

    for key, value in updates.items():
        setattr(schedule, key, value)
    set_updated_at(schedule, now)
    if profile.status == "active":
        await medications_repo.cancel_future_scheduled_for_schedule(
            db, schedule.id, now=now
        )
        await db.flush()
        await doses_generation.generate_future_profile(db, profile, now=now)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="schedule.updated",
        care_profile_id=profile.id,
        target_type="schedule",
        target_id=schedule.id,
        meta={"duplicate_today_acknowledged": True} if warning_applied else {},
        created_at=now,
    )
    await db.commit()
    return _schedule_response(schedule)


async def cancel_schedule(
    db: AsyncSession,
    *,
    profile_id: UUID,
    schedule_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> ScheduleResponse:
    profile, _link = await _profile_context(
        db, profile_id, auth=auth, now=now, write=True
    )
    if auth.user is None:
        raise _forbidden()
    schedule = await medications_repo.get_schedule_for_profile(
        db, profile.id, schedule_id, for_update=True
    )
    if schedule is None:
        raise _not_found()
    await _get_medication(db, profile.id, schedule.medication_id, for_update=True)
    if schedule.cancelled_at is not None:
        await db.commit()
        return _schedule_response(schedule)

    if profile.status == "active":
        await doses_generation.catch_up_profile(db, profile, now=now)
    schedule.cancelled_at = now
    set_updated_at(schedule, now)
    if profile.status == "active":
        await medications_repo.cancel_future_scheduled_for_schedule(
            db, schedule.id, now=now
        )
        await db.flush()
        await doses_generation.generate_future_profile(db, profile, now=now)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="schedule.cancelled",
        care_profile_id=profile.id,
        target_type="schedule",
        target_id=schedule.id,
        created_at=now,
    )
    await db.commit()
    return _schedule_response(schedule)
