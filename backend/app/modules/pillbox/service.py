from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles import service as care_profiles_service
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.models import CareProfile
from app.modules.medications import repository as medications_repo
from app.modules.medications import service as medications_service
from app.modules.medications.schemas import MedicationRef
from app.modules.pillbox import repository as pillbox_repo
from app.modules.pillbox.models import PillBox
from app.modules.pillbox.schemas import (
    PillBoxAcknowledgedBy,
    PillBoxCompartment,
    PillBoxLayoutUpdateRequest,
    PillBoxSizeUpdateRequest,
    PillBoxView,
)

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_LAYOUT_INVALID_MESSAGE = "چیدمان جعبه معتبر نیست."
_MEDICATION_ARCHIVED_MESSAGE = "داروی بایگانی‌شده قابل افزودن به جعبه نیست."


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
    elder_write: bool = False,
) -> CareProfile:
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    if profile is None:
        raise _not_found()

    async def verify_access(*, lock_link: bool = False) -> None:
        if auth.actor_type == "elder":
            if auth.profile is None or auth.profile.id != profile_id:
                raise _not_found()
            if profile.status != "active":
                raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)
            if write and not elder_write:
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
        if elder_write and profile.status != "active":
            raise _forbidden()

    await verify_access()
    if write:
        locked_profile = await care_repo.get_profile_for_update(db, profile_id)
        if locked_profile is None:
            raise _not_found()
        profile = locked_profile
        await verify_access(lock_link=True)
    return profile


def _invalid_size() -> AppError:
    return AppError(
        422,
        "validation_error",
        "اطلاعات واردشده معتبر نیست.",
        details=[
            {
                "field": "size",
                "code": "invalid_pill_box_size",
                "message": "اندازه‌ی جعبه باید ۲، ۴ یا ۶ باشد.",
            }
        ],
    )


def _invalid_layout() -> AppError:
    return AppError(422, "layout_invalid", _LAYOUT_INVALID_MESSAGE)


def _mark_warning(box: PillBox, now: datetime) -> None:
    box.layout_ack_required = True
    box.layout_changed_at = now
    box.layout_acknowledged_at = None
    box.layout_acknowledged_by_type = None
    box.layout_acknowledged_by_id = None


def _companion_actor_id(auth: AuthContext) -> UUID:
    if auth.user is None:
        raise _forbidden()
    return auth.user.id


async def _get_pillbox(
    db: AsyncSession, profile_id: UUID, *, for_update: bool = False
) -> PillBox:
    box = await pillbox_repo.get_by_profile_id(db, profile_id, for_update=for_update)
    if box is None:
        raise _not_found()
    return box


async def reset_layout_baseline(db: AsyncSession, profile_id: UUID) -> None:
    """Treat the current draft layout as the baseline on activation."""
    box = await pillbox_repo.get_by_profile_id(db, profile_id)
    if box is None:
        return
    box.layout_ack_required = False
    box.layout_changed_at = None
    box.layout_acknowledged_at = None
    box.layout_acknowledged_by_type = None
    box.layout_acknowledged_by_id = None


async def mark_layout_changed(
    db: AsyncSession, profile_id: UUID, *, now: datetime
) -> UUID:
    box = await pillbox_repo.get_by_profile_id(db, profile_id, for_update=True)
    if box is None:
        raise AppError(404, "not_found", "مورد درخواستی پیدا نشد.")
    box.layout_ack_required = True
    box.layout_changed_at = now
    box.layout_acknowledged_at = None
    box.layout_acknowledged_by_type = None
    box.layout_acknowledged_by_id = None
    return box.id


async def get_pillbox_view(db: AsyncSession, profile_id: UUID) -> PillBoxView:
    box = await _get_pillbox(db, profile_id)

    medications = await medications_service.active_medications_for_profile(
        db, profile_id
    )
    by_compartment = {
        medication.compartment_number: medication
        for medication in medications
        if medication.compartment_number is not None
        and 1 <= medication.compartment_number <= box.size
    }
    compartments = [
        PillBoxCompartment(
            number=number,
            medication=(
                MedicationRef(
                    id=by_compartment[number].id,
                    name=by_compartment[number].name,
                )
                if number in by_compartment
                else None
            ),
        )
        for number in range(1, box.size + 1)
    ]
    outside_box = [
        MedicationRef(id=medication.id, name=medication.name)
        for medication in medications
        if medication.compartment_number is None
    ]
    acknowledged_by = None
    if (
        box.layout_acknowledged_by_type is not None
        and box.layout_acknowledged_by_id is not None
    ):
        acknowledged_by = PillBoxAcknowledgedBy(
            actor_type=box.layout_acknowledged_by_type,  # type: ignore[arg-type]
            id=box.layout_acknowledged_by_id,
        )

    return PillBoxView(
        profile_id=profile_id,
        size=box.size,
        compartments=compartments,
        outside_box=outside_box,
        layout_ack_required=box.layout_ack_required,
        layout_changed_at=box.layout_changed_at,
        layout_acknowledged_at=box.layout_acknowledged_at,
        layout_acknowledged_by=acknowledged_by,
    )


async def get_pill_box(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> PillBoxView:
    await _profile_context(db, profile_id, auth=auth, now=now, write=False)
    view = await get_pillbox_view(db, profile_id)
    await db.commit()
    return view


async def update_pill_box_size(
    db: AsyncSession,
    *,
    profile_id: UUID,
    payload: PillBoxSizeUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> PillBoxView:
    profile = await _profile_context(db, profile_id, auth=auth, now=now, write=True)
    if payload.size not in (2, 4, 6):
        raise _invalid_size()

    box = await _get_pillbox(db, profile.id, for_update=True)
    active_medications = await medications_service.lock_active_medications(
        db, profile.id
    )
    if payload.size < box.size:
        conflicting_ids = sorted(
            str(medication.id)
            for medication in active_medications
            if medication.compartment_number is not None
            and medication.compartment_number > payload.size
        )
        if conflicting_ids:
            await db.rollback()
            raise AppError(
                409,
                "box_shrink_conflict",
                "داروهایی در خانه‌های بالاتر از اندازه‌ی جدید جعبه هستند.",
                details={"medication_ids": conflicting_ids},
            )

    if payload.size != box.size:
        old_size = box.size
        box.size = payload.size
        if profile.status == "active":
            _mark_warning(box, now)
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=_companion_actor_id(auth),
            action="pill_box.size_changed",
            care_profile_id=profile.id,
            target_type="pill_box",
            target_id=box.id,
            meta={"old_size": old_size, "new_size": payload.size},
            created_at=now,
        )

    view = await get_pillbox_view(db, profile.id)
    await db.commit()
    return view


async def replace_pill_box_layout(
    db: AsyncSession,
    *,
    profile_id: UUID,
    payload: PillBoxLayoutUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> PillBoxView:
    profile = await _profile_context(db, profile_id, auth=auth, now=now, write=True)
    box = await _get_pillbox(db, profile.id, for_update=True)
    assignments: dict[UUID, int] = {}
    compartment_numbers: set[int] = set()
    for assignment in payload.assignments:
        compartment = assignment.compartment_number
        medication_id = assignment.medication_id
        if (
            compartment < 1
            or compartment > box.size
            or compartment in compartment_numbers
            or medication_id in assignments
        ):
            raise _invalid_layout()
        compartment_numbers.add(compartment)
        assignments[medication_id] = compartment

    active_medications = await medications_service.lock_active_medications(
        db, profile.id
    )
    active_by_id = {medication.id: medication for medication in active_medications}
    for medication_id in assignments:
        if medication_id in active_by_id:
            continue
        medication = await medications_repo.get_medication_for_profile(
            db, profile.id, medication_id
        )
        if medication is not None and medication.status == "archived":
            raise AppError(409, "medication_archived", _MEDICATION_ARCHIVED_MESSAGE)
        raise _invalid_layout()

    changed_medications = [
        medication
        for medication in active_medications
        if medication.compartment_number != assignments.get(medication.id)
    ]
    changed = bool(changed_medications)

    if changed:
        for medication in changed_medications:
            medication.compartment_number = None
            set_updated_at(medication, now)
        await db.flush()
        for medication in changed_medications:
            medication.compartment_number = assignments.get(medication.id)
        await db.flush()

        if profile.status == "active":
            _mark_warning(box, now)
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=_companion_actor_id(auth),
            action="pill_box.layout_changed",
            care_profile_id=profile.id,
            target_type="pill_box",
            target_id=box.id,
            created_at=now,
        )

    view = await get_pillbox_view(db, profile.id)
    await db.commit()
    return view


async def acknowledge_pill_box_layout(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> PillBoxView:
    profile = await _profile_context(
        db,
        profile_id,
        auth=auth,
        now=now,
        write=True,
        elder_write=True,
    )
    if profile.status != "active":
        raise _forbidden()
    box = await _get_pillbox(db, profile.id, for_update=True)

    if box.layout_ack_required:
        if auth.actor_type == "elder":
            actor_id = auth.session.id
        else:
            actor_id = _companion_actor_id(auth)
        box.layout_ack_required = False
        box.layout_acknowledged_at = now
        box.layout_acknowledged_by_type = auth.actor_type
        box.layout_acknowledged_by_id = actor_id
        audit_service.write_audit(
            db,
            actor_type=auth.actor_type,
            actor_id=actor_id,
            action="pill_box.layout_acknowledged",
            care_profile_id=profile.id,
            target_type="pill_box",
            target_id=box.id,
            created_at=now,
        )

    view = await get_pillbox_view(db, profile.id)
    await db.commit()
    return view
