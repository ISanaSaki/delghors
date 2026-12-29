from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.audit import service as audit_service
from app.modules.auth import repository as auth_repo
from app.modules.auth.models import User
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.models import CareProfile, CompanionLink
from app.modules.care_profiles.schemas import (
    CompanionLinkView,
    CompanionSummary,
    PaginatedCompanionLinks,
    PaginationMeta,
)

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_LINK_NOT_REVOKED_MESSAGE = "این همراه در وضعیتی نیست که بتوان دوباره به او اجازه داد."


def _not_found() -> AppError:
    return AppError(404, "not_found", _NOT_FOUND_MESSAGE)


def _forbidden() -> AppError:
    return AppError(403, "forbidden", _FORBIDDEN_MESSAGE)


def _link_view(link: CompanionLink, user: User) -> CompanionLinkView:
    return CompanionLinkView(
        id=link.id,
        care_profile_id=link.care_profile_id,
        companion=CompanionSummary(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
        ),
        role=link.role,  # type: ignore[arg-type]
        status=link.status,  # type: ignore[arg-type]
        is_creator=link.is_creator,
        consent_granted_at=link.consent_granted_at,
        consent_revoked_at=link.consent_revoked_at,
        created_at=link.created_at,
    )


def _check_elder_access(
    auth: AuthContext, *, profile: CareProfile | None, profile_id: UUID
) -> CareProfile:
    if auth.actor_type != "elder":
        raise _forbidden()
    if profile is None or auth.profile is None or auth.profile.id != profile_id:
        raise _not_found()
    if profile.status != "active" or auth.session_stage != "full":
        raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)
    return profile


async def _lock_active_profile_for_elder(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> CareProfile:
    if auth.actor_type != "elder":
        raise _forbidden()
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_for_update(db, profile_id)
    try:
        return _check_elder_access(auth, profile=profile, profile_id=profile_id)
    except AppError:
        await db.rollback()
        raise


async def list_companions(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
    limit: int,
    offset: int,
) -> PaginatedCompanionLinks:
    if auth.actor_type != "elder":
        raise _forbidden()
    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_by_id(db, profile_id)
    _check_elder_access(auth, profile=profile, profile_id=profile_id)

    rows, total = await care_repo.list_companion_links_for_profile(
        db, profile_id, limit=limit, offset=offset
    )
    items = [_link_view(link, user) for link, user in rows]
    await db.commit()
    return PaginatedCompanionLinks(
        items=items,
        meta=PaginationMeta(limit=limit, offset=offset, total=total),
    )


async def revoke_companion(
    db: AsyncSession,
    *,
    profile_id: UUID,
    link_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> CompanionLinkView:
    await _lock_active_profile_for_elder(db, profile_id=profile_id, auth=auth, now=now)
    link = await care_repo.get_link_for_profile(
        db, profile_id, link_id, for_update=True
    )
    if link is None:
        await db.rollback()
        raise _not_found()
    user = await auth_repo.get_user_by_id(db, link.user_id)
    if user is None:
        await db.rollback()
        raise _not_found()

    try:
        if link.status != "revoked":
            link.status = "revoked"
            link.consent_revoked_at = now
            audit_service.write_audit(
                db,
                actor_type="elder",
                actor_id=auth.session.id,
                action="consent.revoked",
                care_profile_id=profile_id,
                target_type="companion_link",
                target_id=link.id,
                created_at=now,
            )
        await auth_repo.invalidate_unused_challenges(db, profile_id, now=now)
        view = _link_view(link, user)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return view


async def grant_companion(
    db: AsyncSession,
    *,
    profile_id: UUID,
    link_id: UUID,
    auth: AuthContext,
    now: datetime,
) -> CompanionLinkView:
    await _lock_active_profile_for_elder(db, profile_id=profile_id, auth=auth, now=now)
    link = await care_repo.get_link_for_profile(
        db, profile_id, link_id, for_update=True
    )
    if link is None:
        await db.rollback()
        raise _not_found()
    if link.status not in ("active", "revoked"):
        await db.rollback()
        raise AppError(409, "link_not_revoked", _LINK_NOT_REVOKED_MESSAGE)
    user = await auth_repo.get_user_by_id(db, link.user_id)
    if user is None:
        await db.rollback()
        raise _not_found()

    if link.status == "active":
        view = _link_view(link, user)
        await db.rollback()
        return view

    try:
        link.status = "active"
        link.consent_granted_at = now
        link.consent_revoked_at = None
        audit_service.write_audit(
            db,
            actor_type="elder",
            actor_id=auth.session.id,
            action="consent.granted",
            care_profile_id=profile_id,
            target_type="companion_link",
            target_id=link.id,
            created_at=now,
        )
        view = _link_view(link, user)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return view
