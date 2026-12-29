from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import AuthSession, ElderLoginChallenge, User


async def get_user_by_username(session: AsyncSession, username: str) -> User | None:
    result = await session.execute(
        select(User).where(func.lower(User.username) == username.lower())
    )
    return result.scalar_one_or_none()


async def get_user_for_update_by_username(
    session: AsyncSession, username: str
) -> User | None:
    result = await session.execute(
        select(User)
        .where(func.lower(User.username) == username.lower())
        .with_for_update()
    )
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.get(User, user_id)


async def get_session_by_id(
    session: AsyncSession, session_id: UUID, *, for_update: bool = False
) -> AuthSession | None:
    statement = select(AuthSession).where(AuthSession.id == session_id)
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def revoke_user_sessions(
    session: AsyncSession,
    *,
    user_id: UUID,
    now: datetime,
    reason: str,
) -> int:
    result = await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.actor_type == "companion",
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason=reason)
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)


async def get_session_by_refresh_hash(
    session: AsyncSession,
    refresh_token_hash: str,
    *,
    for_update: bool = False,
) -> AuthSession | None:
    statement = select(AuthSession).where(
        AuthSession.refresh_token_hash == refresh_token_hash
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def list_active_elder_sessions(
    session: AsyncSession,
    profile_id: UUID,
    *,
    for_update: bool = False,
) -> list[AuthSession]:
    statement = (
        select(AuthSession)
        .where(
            AuthSession.actor_type == "elder",
            AuthSession.care_profile_id == profile_id,
            AuthSession.revoked_at.is_(None),
        )
        .order_by(AuthSession.id.asc())
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return list(result.scalars().all())


async def touch_elder_session(
    session: AsyncSession,
    session_id: UUID,
    *,
    now: datetime,
    expires_at: datetime,
) -> None:
    """Slide an elder session forward without ever moving expiry backwards."""
    await session.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id)
        .values(
            last_used_at=func.greatest(
                func.coalesce(AuthSession.last_used_at, now), now
            ),
            expires_at=func.greatest(AuthSession.expires_at, expires_at),
        )
        .execution_options(synchronize_session=False)
    )


async def get_challenge_profile_id(
    session: AsyncSession, challenge_id: UUID
) -> UUID | None:
    result = await session.execute(
        select(ElderLoginChallenge.care_profile_id).where(
            ElderLoginChallenge.id == challenge_id
        )
    )
    return result.scalar_one_or_none()


async def get_challenge_by_id(
    session: AsyncSession,
    challenge_id: UUID,
    *,
    for_update: bool = False,
) -> ElderLoginChallenge | None:
    statement = select(ElderLoginChallenge).where(
        ElderLoginChallenge.id == challenge_id
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def invalidate_unused_challenges(
    session: AsyncSession, profile_id: UUID, *, now: datetime
) -> None:
    await session.execute(
        update(ElderLoginChallenge)
        .where(
            ElderLoginChallenge.care_profile_id == profile_id,
            ElderLoginChallenge.consumed_at.is_(None),
            ElderLoginChallenge.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
        .execution_options(synchronize_session=False)
    )
