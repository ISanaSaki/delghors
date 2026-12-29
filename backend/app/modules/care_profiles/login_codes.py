from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import generate_elder_login_code, hash_elder_login_code
from app.modules.audit import service as audit_service
from app.modules.auth import service as auth_service
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.care_profiles.expiry import purge_expired_drafts
from app.modules.care_profiles.schemas import ElderLoginCodeResponse
from app.modules.care_profiles.service import link_matches_profile

_NOT_FOUND_MESSAGE = "مورد درخواستی پیدا نشد."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."
_RATE_LIMITED_MESSAGE = "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید."


async def create_login_code(
    db: AsyncSession,
    *,
    profile_id: UUID,
    auth: AuthContext,
    now: datetime,
    settings: Settings,
) -> ElderLoginCodeResponse:
    if auth.actor_type != "companion" or auth.user is None:
        raise AppError(403, "forbidden", _FORBIDDEN_MESSAGE)

    await purge_expired_drafts(db, now=now)
    profile = await care_repo.get_profile_for_update(db, profile_id)
    if profile is None:
        await db.rollback()
        raise AppError(404, "not_found", _NOT_FOUND_MESSAGE)

    link = await care_repo.get_link_for_user(
        db, profile_id, auth.user.id, for_update=True
    )
    if link is None or not link_matches_profile(profile, link):
        await db.rollback()
        raise AppError(404, "not_found", _NOT_FOUND_MESSAGE)
    if profile.status == "active" and link.role != "manager":
        await db.rollback()
        raise AppError(403, "forbidden", _FORBIDDEN_MESSAGE)

    retry_after = rate_limiter.consume(
        f"elder-login-code:{profile_id}",
        limit=settings.elder_login_code_rate_limit,
        window_seconds=settings.elder_login_code_window_minutes * 60,
        now=now,
    )
    if retry_after is not None:
        await db.rollback()
        raise AppError(
            429,
            "rate_limited",
            _RATE_LIMITED_MESSAGE,
            headers={"Retry-After": str(retry_after)},
        )

    code = generate_elder_login_code()
    expires_at = now + timedelta(minutes=settings.elder_login_code_ttl_minutes)
    challenge_id = await auth_service.replace_elder_login_challenge(
        db,
        profile_id=profile_id,
        created_by_user_id=auth.user.id,
        code_hash=hash_elder_login_code(code, pepper=settings.login_code_pepper),
        expires_at=expires_at,
        now=now,
    )
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=auth.user.id,
        action="elder_login_code.created",
        care_profile_id=profile_id,
        target_type="elder_login_challenge",
        target_id=challenge_id,
        created_at=now,
    )
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    login_url = f"{settings.frontend_base_url.rstrip('/')}/elder/enter?c={challenge_id}"
    return ElderLoginCodeResponse(
        challenge_id=challenge_id,
        code=code,
        expires_at=expires_at,
        login_url=login_url,
        qr_payload=login_url,
    )
