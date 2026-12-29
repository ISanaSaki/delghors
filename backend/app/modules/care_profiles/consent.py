from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth import service as auth_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles.schemas import (
    CareProfileResponse,
    ConsentCompanionSummary,
    ConsentDecisionRequest,
    ConsentProfileSummary,
    ElderConsentResponse,
)
from app.modules.care_profiles.service import profile_response
from app.modules.doses import generation as doses_generation
from app.modules.pillbox import service as pillbox_service

_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_UNAUTHORIZED_MESSAGE = "برای این کار باید دوباره وارد شوید."
_ALREADY_RESOLVED_MESSAGE = "رضایت قبلاً ثبت یا رد شده است."
_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."

PERMISSIONS = [
    "دیدن و ویرایش داروها، زمان‌ها، جعبه و نوبت‌ها",
    "دیدن مشخصات و تنظیمات پروفایل",
    "ساختن کد ورود برای دستگاه جدید",
]
NOTICE = "تا وقتی اجازه ندهید، این پروفایل فعال نمی‌شود و یادآوری‌ها شروع نمی‌شوند."


@dataclass(frozen=True)
class ConsentOutcome:
    decision: str
    profile: CareProfileResponse | None = None


def _already_resolved() -> AppError:
    return AppError(409, "consent_already_resolved", _ALREADY_RESOLVED_MESSAGE)


def _require_pending_elder(auth: AuthContext) -> None:
    if auth.actor_type != "elder":
        raise AppError(403, "forbidden", _FORBIDDEN_MESSAGE)
    if auth.session_stage != "consent_pending":
        raise _already_resolved()
    if auth.profile is None:
        raise AppError(401, "unauthorized", _UNAUTHORIZED_MESSAGE)


async def get_consent(
    db: AsyncSession,
    *,
    auth: AuthContext,
) -> ElderConsentResponse:
    _require_pending_elder(auth)
    if auth.profile is None:
        raise AppError(401, "unauthorized", _UNAUTHORIZED_MESSAGE)
    profile = await care_repo.get_profile_by_id(db, auth.profile.id)
    link = (
        await care_repo.get_setup_creator_link(db, auth.profile.id)
        if profile is not None and profile.status == "pending_activation"
        else None
    )
    if profile is None or link is None:
        raise _already_resolved()
    companion = await auth_service.get_user_by_id(db, link.user_id)
    if companion is None:
        raise AppError(404, "not_found", _NOT_FOUND_MESSAGE)
    return ElderConsentResponse(
        profile=ConsentProfileSummary(
            id=profile.id,
            elder_display_name=profile.elder_display_name,
        ),
        companion=ConsentCompanionSummary(
            id=companion.id,
            username=companion.username,
            display_name=companion.display_name,
        ),
        requested_role="manager",
        permissions=list(PERMISSIONS),
        notice=NOTICE,
    )


async def submit_consent(
    db: AsyncSession,
    payload: ConsentDecisionRequest,
    *,
    auth: AuthContext,
    now: datetime,
) -> ConsentOutcome:
    _require_pending_elder(auth)
    if auth.profile is None:
        raise AppError(401, "unauthorized", _UNAUTHORIZED_MESSAGE)
    profile = await care_repo.get_profile_for_update(db, auth.profile.id)
    if profile is None:
        await db.rollback()
        raise _already_resolved()
    link = await care_repo.get_setup_creator_link(db, profile.id, for_update=True)
    if profile.status != "pending_activation" or link is None:
        await db.rollback()
        raise _already_resolved()

    if payload.decision == "reject":
        try:
            await care_repo.delete_profile(db, profile.id)
            audit_service.write_audit(
                db,
                actor_type="elder",
                actor_id=auth.session.id,
                action="profile.setup_rejected",
                care_profile_id=profile.id,
                created_at=now,
            )
            await db.commit()
        except Exception:
            await db.rollback()
            raise
        return ConsentOutcome(decision="reject")

    try:
        link.status = "active"
        link.consent_granted_at = now
        link.consent_revoked_at = None
        profile.status = "active"
        profile.setup_expires_at = None
        profile.activated_at = now
        profile.dose_generated_through = now
        set_updated_at(profile, now)
        await pillbox_service.reset_layout_baseline(db, profile.id)
        audit_service.write_audit(
            db,
            actor_type="elder",
            actor_id=auth.session.id,
            action="consent.granted",
            care_profile_id=profile.id,
            target_type="companion_link",
            target_id=link.id,
            created_at=now,
        )
        audit_service.write_audit(
            db,
            actor_type="elder",
            actor_id=auth.session.id,
            action="profile.activated",
            care_profile_id=profile.id,
            target_type="care_profile",
            target_id=profile.id,
            created_at=now,
        )
        await db.flush()
        await doses_generation.generate_future_profile(db, profile, now=now)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return ConsentOutcome(
        decision="accept",
        profile=profile_response(profile, has_active_manager=True),
    )
