from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import rate_limiter
from app.core.security import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    InvalidAccessToken,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    normalize_username,
    parse_refresh_token,
    tokens_match,
    verify_password,
)
from app.db.mixins import set_updated_at
from app.modules.audit import service as audit_service
from app.modules.auth import repository as auth_repo
from app.modules.auth.models import AuthSession, User
from app.modules.auth.schemas import (
    CompanionLoginRequest,
    CompanionRegisterRequest,
    MeResponse,
    ProfileSummary,
    SessionResponse,
    UserSummary,
)
from app.modules.care_profiles.models import CareProfile

SessionStage = Literal["full", "consent_pending"]


class CompanionNotFoundError(Exception):
    """Raised by the admin password-reset service for an unknown username."""


class WeakPasswordError(ValueError):
    """Raised by the admin password-reset service for an invalid password."""


@dataclass(frozen=True)
class IssuedSession:
    response: SessionResponse
    refresh_token: str
    csrf_token: str
    refresh_max_age: int


@dataclass(frozen=True)
class AuthContext:
    session: AuthSession
    actor_type: str
    user: User | None
    profile: CareProfile | None
    session_stage: SessionStage


def _rate_limited(retry_after: int) -> AppError:
    return AppError(
        429,
        "rate_limited",
        "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید.",
        headers={"Retry-After": str(retry_after)},
    )


def _invalid_credentials() -> AppError:
    return AppError(401, "invalid_credentials", "نام کاربری یا رمز عبور نادرست است.")


def _unauthorized() -> AppError:
    return AppError(401, "unauthorized", "برای این کار باید دوباره وارد شوید.")


def _session_revoked() -> AppError:
    return AppError(
        401, "session_revoked", "نشست شما پایان یافته است؛ دوباره وارد شوید."
    )


def _csrf_failed() -> AppError:
    return AppError(403, "csrf_failed", "اعتبارسنجی امنیتی درخواست ناموفق بود.")


def _user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id, username=user.username, display_name=user.display_name
    )


def _new_session(
    db: AsyncSession,
    *,
    actor_type: str,
    user_id: UUID | None,
    profile_id: UUID | None,
    now: datetime,
    settings: Settings,
) -> tuple[AuthSession, str, str]:
    session_id = uuid4()
    refresh_token = generate_refresh_token(session_id)
    csrf_token = generate_csrf_token()
    auth_session = AuthSession(
        id=session_id,
        actor_type=actor_type,
        user_id=user_id,
        care_profile_id=profile_id,
        refresh_token_hash=hash_token(refresh_token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
        created_at=now,
    )
    db.add(auth_session)
    return auth_session, refresh_token, csrf_token


def _issue_session(
    auth_session: AuthSession,
    *,
    user: User,
    refresh_token: str,
    csrf_token: str,
    now: datetime,
    settings: Settings,
) -> IssuedSession:
    access_token = create_access_token(
        session_id=auth_session.id,
        actor_type="companion",
        now=now,
        ttl_seconds=settings.access_token_ttl_seconds,
        secret_key=settings.secret_key,
    )
    response = SessionResponse(
        access_token=access_token,
        expires_in=settings.access_token_ttl_seconds,
        actor_type="companion",
        session_stage="full",
        user=_user_summary(user),
        profile=None,
    )
    return IssuedSession(
        response=response,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        refresh_max_age=settings.refresh_token_ttl_days * 86400,
    )


async def register_companion(
    db: AsyncSession,
    payload: CompanionRegisterRequest,
    *,
    ip: str,
    now: datetime,
    settings: Settings,
) -> IssuedSession:
    retry_after = rate_limiter.consume(
        f"register:{ip}",
        limit=settings.register_max_per_hour,
        window_seconds=60 * 60,
        now=now,
    )
    if retry_after is not None:
        raise _rate_limited(retry_after)

    existing = await auth_repo.get_user_by_username(db, payload.username)
    if existing is not None:
        raise AppError(409, "username_taken", "این نام کاربری قبلاً استفاده شده است.")

    user = User(
        username=payload.username,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise AppError(
            409, "username_taken", "این نام کاربری قبلاً استفاده شده است."
        ) from None

    auth_session, refresh_token, csrf_token = _new_session(
        db,
        actor_type="companion",
        user_id=user.id,
        profile_id=None,
        now=now,
        settings=settings,
    )
    audit_service.write_audit(
        db,
        actor_type="companion",
        actor_id=user.id,
        action="companion.registered",
        target_type="user",
        target_id=user.id,
        created_at=now,
    )
    await db.commit()
    return _issue_session(
        auth_session,
        user=user,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        now=now,
        settings=settings,
    )


async def login_companion(
    db: AsyncSession,
    payload: CompanionLoginRequest,
    *,
    ip: str,
    now: datetime,
    settings: Settings,
) -> IssuedSession:
    username = normalize_username(payload.username)
    key = f"login:{ip}:{username}"
    window_seconds = settings.login_window_minutes * 60
    retry_after = rate_limiter.retry_after(
        key,
        limit=settings.login_max_failures,
        window_seconds=window_seconds,
        now=now,
    )
    if retry_after is not None:
        raise _rate_limited(retry_after)

    user = await auth_repo.get_user_by_username(db, username)
    if user is None or not verify_password(user.password_hash, payload.password):
        rate_limiter.record(key, window_seconds=window_seconds, now=now)
        audit_service.write_audit(
            db,
            actor_type="companion",
            actor_id=user.id if user is not None else None,
            action="companion.login_failed",
            target_type="user" if user is not None else None,
            target_id=user.id if user is not None else None,
            created_at=now,
        )
        await db.commit()
        raise _invalid_credentials()

    rate_limiter.reset(key)
    auth_session, refresh_token, csrf_token = _new_session(
        db,
        actor_type="companion",
        user_id=user.id,
        profile_id=None,
        now=now,
        settings=settings,
    )
    await db.commit()
    return _issue_session(
        auth_session,
        user=user,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        now=now,
        settings=settings,
    )


async def refresh_session(
    db: AsyncSession,
    *,
    refresh_token: str | None,
    csrf_cookie: str | None,
    csrf_header: str | None,
    now: datetime,
    settings: Settings,
) -> IssuedSession:
    if not refresh_token:
        raise _unauthorized()
    parsed = parse_refresh_token(refresh_token)
    if parsed is None:
        raise _unauthorized()
    session_id, _ = parsed

    auth_session = await auth_repo.get_session_by_id(db, session_id, for_update=True)
    if auth_session is None:
        raise _unauthorized()
    if auth_session.actor_type != "companion":
        raise _session_revoked()
    if auth_session.revoked_at is not None or auth_session.expires_at <= now:
        raise _session_revoked()

    if not tokens_match(hash_token(refresh_token), auth_session.refresh_token_hash):
        auth_session.revoked_at = now
        auth_session.revoked_reason = "refresh_token_reuse"
        await db.commit()
        raise _session_revoked()

    if (
        not csrf_cookie
        or not csrf_header
        or not tokens_match(csrf_cookie, csrf_header)
        or not tokens_match(hash_token(csrf_header), auth_session.csrf_token_hash)
    ):
        raise _csrf_failed()

    if auth_session.user_id is None:
        raise _session_revoked()
    user = await auth_repo.get_user_by_id(db, auth_session.user_id)
    if user is None:
        raise _session_revoked()

    new_refresh_token = generate_refresh_token(auth_session.id)
    new_csrf_token = generate_csrf_token()
    auth_session.refresh_token_hash = hash_token(new_refresh_token)
    auth_session.csrf_token_hash = hash_token(new_csrf_token)
    auth_session.expires_at = now + timedelta(days=settings.refresh_token_ttl_days)
    auth_session.last_used_at = now
    await db.commit()

    return _issue_session(
        auth_session,
        user=user,
        refresh_token=new_refresh_token,
        csrf_token=new_csrf_token,
        now=now,
        settings=settings,
    )


async def authenticate_access_token(
    db: AsyncSession,
    token: str,
    *,
    now: datetime,
    settings: Settings,
) -> AuthContext:
    try:
        claims = decode_access_token(token, now=now, secret_key=settings.secret_key)
    except InvalidAccessToken:
        raise _unauthorized() from None

    auth_session = await auth_repo.get_session_by_id(db, claims.session_id)
    if (
        auth_session is None
        or auth_session.actor_type != claims.actor_type
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= now
    ):
        raise _unauthorized()

    user: User | None = None
    profile: CareProfile | None = None
    if auth_session.actor_type == "companion":
        if auth_session.user_id is None:
            raise _unauthorized()
        user = await auth_repo.get_user_by_id(db, auth_session.user_id)
        if user is None:
            raise _unauthorized()
        stage: SessionStage = "full"
    elif auth_session.actor_type == "elder":
        if auth_session.care_profile_id is None:
            raise _unauthorized()
        from app.modules.care_profiles import service as care_profiles_service
        from app.modules.care_profiles.expiry import purge_expired_drafts

        await purge_expired_drafts(db, now=now)
        profile = await care_profiles_service.get_profile_by_id(
            db, auth_session.care_profile_id
        )
        if profile is None:
            raise _unauthorized()
        stage = "consent_pending" if profile.status == "pending_activation" else "full"
    else:
        raise _unauthorized()

    auth_session.last_used_at = now
    await db.commit()
    return AuthContext(
        session=auth_session,
        actor_type=auth_session.actor_type,
        user=user,
        profile=profile,
        session_stage=stage,
    )


def me_response(context: AuthContext) -> MeResponse:
    if context.actor_type == "companion":
        if context.user is None:
            raise _unauthorized()
        return MeResponse(
            actor_type="companion",
            session_stage="full",
            user=_user_summary(context.user),
            profile=None,
        )
    if context.profile is None:
        raise _unauthorized()
    return MeResponse(
        actor_type="elder",
        session_stage=context.session_stage,
        user=None,
        profile=ProfileSummary(
            id=context.profile.id,
            elder_display_name=context.profile.elder_display_name,
            status=context.profile.status,
        ),
    )


async def logout_session(
    db: AsyncSession,
    *,
    refresh_token: str | None,
    csrf_cookie: str | None,
    csrf_header: str | None,
    now: datetime,
) -> None:
    if not refresh_token:
        return
    parsed = parse_refresh_token(refresh_token)
    if parsed is None:
        return
    session_id, _ = parsed

    auth_session = await auth_repo.get_session_by_id(db, session_id, for_update=True)
    if auth_session is None or auth_session.revoked_at is not None:
        return

    if (
        not csrf_cookie
        or not csrf_header
        or not tokens_match(csrf_cookie, csrf_header)
        or not tokens_match(hash_token(csrf_header), auth_session.csrf_token_hash)
    ):
        raise _csrf_failed()

    auth_session.revoked_at = now
    auth_session.revoked_reason = "logout"
    if auth_session.actor_type == "companion":
        actor_id = auth_session.user_id
    else:
        actor_id = auth_session.id
    audit_service.write_audit(
        db,
        actor_type=auth_session.actor_type,
        actor_id=actor_id,
        action="auth.logout",
        target_type="auth_session",
        target_id=auth_session.id,
        created_at=now,
    )
    await db.commit()


async def reset_companion_password(
    db: AsyncSession,
    *,
    username: str,
    new_password: str,
    now: datetime,
) -> UUID:
    normalized = normalize_username(username)
    if not PASSWORD_MIN_LENGTH <= len(new_password) <= PASSWORD_MAX_LENGTH:
        raise WeakPasswordError("password must be 8..128 characters")
    new_hash = hash_password(new_password)

    async with db.begin():
        user = await auth_repo.get_user_for_update_by_username(db, normalized)
        if user is None:
            raise CompanionNotFoundError
        user_id = user.id
        user.password_hash = new_hash
        set_updated_at(user, now)
        await auth_repo.revoke_user_sessions(
            db, user_id=user_id, now=now, reason="admin_password_reset"
        )
        audit_service.write_audit(
            db,
            actor_type="system",
            actor_id=None,
            action="companion.password_reset",
            target_type="user",
            target_id=user_id,
            meta={"via": "admin_cli"},
            created_at=now,
        )
    return user_id
