from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.mixins import set_updated_at
from app.modules.appointments import repository as appointments_repo
from app.modules.appointments.models import Appointment
from app.modules.appointments.schemas import (
    AppointmentCreateRequest,
    AppointmentListMeta,
    AppointmentResponse,
    AppointmentUpdateRequest,
    PaginatedAppointments,
)
from app.modules.audit import service as audit_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles import service as care_profiles_service
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.models import CareProfile

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_INVALID_DATETIME_MESSAGE = "زمان باید تاریخ و زمان معتبر همراه با منطقه‌ی زمانی باشد."


def _not_found() -> AppError:
    return AppError(404, "not_found", _NOT_FOUND_MESSAGE)


def _forbidden() -> AppError:
    return AppError(403, "forbidden", _FORBIDDEN_MESSAGE)


async def _profile_context(
    db: AsyncSession,
    profile_id: UUID,
    *,
    auth: AuthContext,
    now: datetime,
    write: bool,
) -> CareProfile:
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    if profile is None:
        raise _not_found()

    async def verify(*, lock_link: bool = False) -> None:
        if auth.actor_type == "elder":
            if auth.profile is None or auth.profile.id != profile_id:
                raise _not_found()
            if profile.status != "active":
                raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)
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

    await verify()
    if write:
        locked_profile = await care_repo.get_profile_for_update(db, profile_id)
        if locked_profile is None:
            raise _not_found()
        profile = locked_profile
        await verify(lock_link=True)
    return profile


def _validate_filter(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise AppError(
            422,
            "validation_error",
            "اطلاعات واردشده معتبر نیست.",
            details=[
                {
                    "field": field,
                    "code": "invalid_appointment_datetime",
                    "message": _INVALID_DATETIME_MESSAGE,
                }
            ],
        )
    return value.astimezone(UTC)


def _response(appointment: Appointment) -> AppointmentResponse:
    return AppointmentResponse.model_validate(appointment, from_attributes=True)


async def list_appointments(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    starts_at_from: datetime | None,
    starts_at_to: datetime | None,
    limit: int,
    offset: int,
    now: datetime,
) -> PaginatedAppointments:
    await _profile_context(db, profile_id, auth=auth, now=now, write=False)
    from_utc = _validate_filter(starts_at_from, "from")
    to_utc = _validate_filter(starts_at_to, "to")
    rows, total = await appointments_repo.list_for_profile(
        db,
        profile_id,
        starts_at_from=from_utc,
        starts_at_to=to_utc,
        limit=limit,
        offset=offset,
    )
    await db.commit()
    return PaginatedAppointments(
        items=[_response(row) for row in rows],
        meta=AppointmentListMeta(limit=limit, offset=offset, total=total),
    )


async def create_appointment(
    db: AsyncSession,
    *,
    profile_id: UUID,
    payload: AppointmentCreateRequest,
    auth: AuthContext,
    now: datetime,
) -> AppointmentResponse:
    profile = await _profile_context(db, profile_id, auth=auth, now=now, write=True)
    if auth.user is None:
        raise _forbidden()
    appointment = Appointment(
        id=uuid4(),
        care_profile_id=profile.id,
        **payload.model_dump(),
        created_at=now,
        updated_at=now,
    )
    db.add(appointment)
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="appointment.created",
        care_profile_id=profile.id,
        target_type="appointment",
        target_id=appointment.id,
        created_at=now,
    )
    await db.commit()
    return _response(appointment)


async def update_appointment(
    db: AsyncSession,
    *,
    profile_id: UUID,
    appointment_id: UUID,
    payload: AppointmentUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> AppointmentResponse:
    profile = await _profile_context(db, profile_id, auth=auth, now=now, write=True)
    if auth.user is None:
        raise _forbidden()
    appointment = await appointments_repo.get_for_profile(
        db, profile.id, appointment_id, for_update=True
    )
    if appointment is None:
        raise _not_found()

    updates = payload.model_dump(exclude_unset=True)
    changed = any(getattr(appointment, key) != value for key, value in updates.items())
    if changed:
        for key, value in updates.items():
            setattr(appointment, key, value)
        set_updated_at(appointment, now)
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=auth.user.id,
            action="appointment.updated",
            care_profile_id=profile.id,
            target_type="appointment",
            target_id=appointment.id,
            created_at=now,
        )
    await db.commit()
    return _response(appointment)


async def delete_appointment(
    db: AsyncSession,
    *,
    profile_id: UUID,
    appointment_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> None:
    profile = await _profile_context(db, profile_id, auth=auth, now=now, write=True)
    if auth.user is None:
        raise _forbidden()
    appointment = await appointments_repo.get_for_profile(
        db, profile.id, appointment_id, for_update=True
    )
    if appointment is None:
        raise _not_found()

    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="appointment.deleted",
        care_profile_id=profile.id,
        target_type="appointment",
        target_id=appointment.id,
        created_at=now,
    )
    await appointments_repo.delete(db, appointment)
    await db.commit()
