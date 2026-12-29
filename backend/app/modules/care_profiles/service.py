from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.models import CareProfile, CompanionLink
from app.modules.care_profiles.schemas import (
    CareProfileCreateRequest,
    CareProfileListItem,
    CareProfileResponse,
    CareProfileUpdateRequest,
    PaginatedCareProfiles,
    PaginationMeta,
    ProfileAccess,
    ProfileDetail,
)
from app.modules.doses import generation as doses_generation
from app.modules.doses import repository as doses_repo
from app.modules.medications import service as medications_service
from app.modules.pillbox import service as pillbox_service
from app.modules.pillbox.models import PillBox

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_DUPLICATE_TODAY_MESSAGE = (
    "برای برخی داروها امروز نوبت ثبت شده است و این تغییر یک نوبت دیگر "
    "امروز اضافه می‌کند."
)
_SNOOZE_WINDOW_MESSAGE = "مدت «بعداً» باید کمتر از پنجره‌ی زمانی دوز باشد."


def _not_found() -> AppError:
    return AppError(404, "not_found", _NOT_FOUND_MESSAGE)


def _forbidden() -> AppError:
    return AppError(403, "forbidden", _FORBIDDEN_MESSAGE)


async def get_profile_by_id(db: AsyncSession, profile_id: UUID) -> CareProfile | None:
    """Internal read used by shared authentication for elder sessions."""
    return await care_repo.get_profile_by_id(db, profile_id)


async def lock_care_profile(db: AsyncSession, profile_id: UUID) -> CareProfile | None:
    """Lock a profile row for cross-module auth and session operations."""
    return await care_repo.get_profile_for_update(db, profile_id)


async def profile_has_active_manager(db: AsyncSession, profile_id: UUID) -> bool:
    return await care_repo.profile_has_active_manager(db, profile_id)


def _require_companion(auth: AuthContext) -> None:
    if auth.actor_type != "companion":
        raise _forbidden()


def link_matches_profile(profile: CareProfile, link: CompanionLink) -> bool:
    if profile.status == "pending_activation":
        return link.status == "setup" and link.is_creator
    if profile.status == "active":
        return link.status == "active"
    return False


def profile_response(
    profile: CareProfile, *, has_active_manager: bool
) -> CareProfileResponse:
    return CareProfileResponse(
        id=profile.id,
        elder_display_name=profile.elder_display_name,
        timezone=profile.timezone,
        dose_window_minutes=profile.dose_window_minutes,
        snooze_minutes=profile.snooze_minutes,
        status=profile.status,  # type: ignore[arg-type]
        setup_expires_at=profile.setup_expires_at,
        activated_at=profile.activated_at,
        has_active_manager=has_active_manager,
        no_manager_warning=(profile.status == "active" and not has_active_manager),
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def _companion_access(link: CompanionLink) -> ProfileAccess:
    return ProfileAccess(
        actor_type="companion",
        role=link.role,  # type: ignore[arg-type]
        link_id=link.id,
        link_status=link.status,  # type: ignore[arg-type]
        is_creator=link.is_creator,
    )


def _elder_access() -> ProfileAccess:
    return ProfileAccess(
        actor_type="elder",
        role=None,
        link_id=None,
        link_status=None,
        is_creator=False,
    )


async def _build_detail(
    db: AsyncSession,
    profile: CareProfile,
    *,
    access: ProfileAccess,
) -> ProfileDetail:
    has_active_manager = await care_repo.profile_has_active_manager(db, profile.id)
    box = await pillbox_service.get_pillbox_view(db, profile.id)
    return ProfileDetail(
        profile=profile_response(profile, has_active_manager=has_active_manager),
        box=box,
        access=access,
    )


async def create_care_profile(
    db: AsyncSession,
    payload: CareProfileCreateRequest,
    *,
    auth: AuthContext,
    now: datetime,
    settings: Settings,
) -> ProfileDetail:
    _require_companion(auth)
    if auth.user is None:
        raise _forbidden()
    user_id = auth.user.id
    await purge_expired_drafts(db, now=now)

    profile_id = uuid4()
    link_id = uuid4()
    profile = CareProfile(
        id=profile_id,
        created_by_user_id=user_id,
        elder_display_name=payload.elder_display_name,
        timezone=payload.timezone,
        dose_window_minutes=settings.dose_window_default_minutes,
        snooze_minutes=settings.snooze_default_minutes,
        status="pending_activation",
        setup_expires_at=now + timedelta(hours=settings.setup_draft_ttl_hours),
        activated_at=None,
        dose_generated_through=None,
        created_at=now,
        updated_at=now,
    )
    link = CompanionLink(
        id=link_id,
        care_profile_id=profile_id,
        user_id=user_id,
        role="manager",
        status="setup",
        is_creator=True,
        created_at=now,
    )
    box = PillBox(
        id=uuid4(),
        care_profile_id=profile_id,
        size=payload.pill_box_size,
        layout_ack_required=False,
    )
    db.add_all([profile, link, box])
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=user_id,
        action="profile.draft_created",
        care_profile_id=profile_id,
        target_type="care_profile",
        target_id=profile_id,
        created_at=now,
    )
    try:
        await db.flush()
        detail = await _build_detail(db, profile, access=_companion_access(link))
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return detail


async def list_care_profiles(
    db: AsyncSession,
    *,
    auth: AuthContext,
    limit: int,
    offset: int,
    now: datetime,
) -> PaginatedCareProfiles:
    _require_companion(auth)
    if auth.user is None:
        raise _forbidden()
    await purge_expired_drafts(db, now=now)

    rows, total = await care_repo.list_profiles_for_companion(
        db, auth.user.id, limit=limit, offset=offset
    )
    items = [
        CareProfileListItem(
            id=profile.id,
            elder_display_name=profile.elder_display_name,
            timezone=profile.timezone,
            status=profile.status,  # type: ignore[arg-type]
            setup_expires_at=profile.setup_expires_at,
            pill_box_size=box_size,
            link_id=link.id,
            role=link.role,  # type: ignore[arg-type]
            link_status=link.status,  # type: ignore[arg-type]
            is_creator=link.is_creator,
            has_active_manager=(profile.status == "active" and has_active_manager),
            no_manager_warning=(profile.status == "active" and not has_active_manager),
            created_at=profile.created_at,
        )
        for profile, link, box_size, has_active_manager in rows
    ]

    active_ids = sorted(
        {profile.id for profile, _, _, _ in rows if profile.status == "active"},
        key=str,
    )
    for profile_id in active_ids:
        locked = await care_repo.get_profile_for_update(db, profile_id)
        if locked is not None and locked.status == "active":
            await doses_generation.run_generation_profile(db, locked, now=now)
    await db.commit()

    return PaginatedCareProfiles(
        items=items,
        meta=PaginationMeta(limit=limit, offset=offset, total=total),
    )


async def get_care_profile(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> ProfileDetail:
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    if profile is None:
        raise _not_found()

    if auth.actor_type == "companion":
        if auth.user is None:
            raise _not_found()
        link = await care_repo.get_link_for_user(db, profile_id, auth.user.id)
        if link is None or not link_matches_profile(profile, link):
            raise _not_found()
        access = _companion_access(link)
    elif auth.actor_type == "elder":
        if auth.profile is None or auth.profile.id != profile_id:
            raise _not_found()
        if profile.status == "pending_activation":
            raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)
        access = _elder_access()
    else:
        raise _forbidden()

    if profile.status == "active":
        locked = await care_repo.get_profile_for_update(db, profile_id)
        if locked is None or locked.status != "active":
            raise _not_found()
        await doses_generation.run_generation_profile(db, locked, now=now)
        detail = await _build_detail(db, locked, access=access)
        await db.commit()
        return detail

    detail = await _build_detail(db, profile, access=access)
    await db.commit()
    return detail


async def update_care_profile(
    db: AsyncSession,
    *,
    profile_id: UUID,
    payload: CareProfileUpdateRequest,
    auth: AuthContext,
    now: datetime,
) -> ProfileDetail:
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    if profile is None:
        raise _not_found()

    if auth.actor_type == "elder":
        if auth.profile is None or auth.profile.id != profile_id:
            raise _not_found()
        if profile.status == "pending_activation":
            raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)
        raise _forbidden()
    if auth.actor_type != "companion" or auth.user is None:
        raise _forbidden()

    link = await care_repo.get_link_for_user(db, profile_id, auth.user.id)
    if link is None or not link_matches_profile(profile, link):
        raise _not_found()
    if profile.status == "active" and link.role != "manager":
        raise _forbidden()

    locked = await care_repo.get_profile_for_update(db, profile_id)
    if locked is None:
        raise _not_found()
    profile = locked

    updates = {
        key: value
        for key, value in payload.model_dump(exclude_unset=True).items()
        if key != "confirm_duplicate_today"
    }
    new_window = updates.get("dose_window_minutes", profile.dose_window_minutes)
    new_snooze = updates.get("snooze_minutes", profile.snooze_minutes)
    if new_snooze >= new_window:
        raise AppError(
            422,
            "validation_error",
            "اطلاعات واردشده معتبر نیست.",
            details=[
                {
                    "field": "snooze_minutes",
                    "code": "invalid_snooze_window",
                    "message": _SNOOZE_WINDOW_MESSAGE,
                }
            ],
        )

    name_changed = (
        "elder_display_name" in updates
        and updates["elder_display_name"] != profile.elder_display_name
    )
    timezone_changed = "timezone" in updates and updates["timezone"] != profile.timezone
    window_changed = (
        "dose_window_minutes" in updates
        and updates["dose_window_minutes"] != profile.dose_window_minutes
    )
    snooze_changed = (
        "snooze_minutes" in updates
        and updates["snooze_minutes"] != profile.snooze_minutes
    )
    any_changed = name_changed or timezone_changed or window_changed or snooze_changed
    warning_applied = False

    if profile.status == "active":
        await medications_service.lock_active_medications(db, profile.id)
        await doses_generation.catch_up_profile(db, profile, now=now)
        if timezone_changed:
            warning = await doses_generation.duplicate_today_medications(
                db,
                profile,
                new_timezone=updates["timezone"],
                now=now,
            )
            if warning and not payload.confirm_duplicate_today:
                await db.rollback()
                raise AppError(
                    409,
                    "duplicate_today_warning",
                    _DUPLICATE_TODAY_MESSAGE,
                    details={"medications": warning},
                )
            warning_applied = bool(warning)
            for field, value in updates.items():
                setattr(profile, field, value)
            set_updated_at(profile, now)
            await doses_repo.cancel_future_scheduled(db, profile.id, now=now)
            await doses_generation.generate_future_profile(db, profile, now=now)
        elif window_changed or snooze_changed:
            for field, value in updates.items():
                setattr(profile, field, value)
            set_updated_at(profile, now)
            await doses_generation.refresh_future_snapshots(db, profile, now=now)
            await doses_generation.generate_future_profile(db, profile, now=now)
        else:
            if any_changed:
                for field, value in updates.items():
                    setattr(profile, field, value)
                set_updated_at(profile, now)
            await doses_generation.generate_future_profile(db, profile, now=now)
    elif any_changed:
        for field, value in updates.items():
            setattr(profile, field, value)
        set_updated_at(profile, now)

    if any_changed:
        meta = {"duplicate_today_acknowledged": True} if warning_applied else {}
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=auth.user.id,
            action="profile.settings_updated",
            care_profile_id=profile.id,
            target_type="care_profile",
            target_id=profile.id,
            meta=meta,
            created_at=now,
        )

    detail = await _build_detail(db, profile, access=_companion_access(link))
    await db.commit()
    return detail
