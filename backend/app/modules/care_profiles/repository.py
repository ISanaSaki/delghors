from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.modules.auth.models import User
from app.modules.care_profiles.models import CareProfile, CompanionLink
from app.modules.pillbox.models import PillBox


async def get_profile_by_id(
    session: AsyncSession, profile_id: UUID
) -> CareProfile | None:
    return await session.get(CareProfile, profile_id)


async def get_profile_for_update(
    session: AsyncSession, profile_id: UUID
) -> CareProfile | None:
    result = await session.execute(
        select(CareProfile).where(CareProfile.id == profile_id).with_for_update()
    )
    return result.scalar_one_or_none()


async def get_profiles_for_update(
    session: AsyncSession, profile_ids: list[UUID]
) -> list[CareProfile]:
    if not profile_ids:
        return []
    result = await session.execute(
        select(CareProfile)
        .where(CareProfile.id.in_(profile_ids))
        .order_by(CareProfile.id.asc())
        .with_for_update()
    )
    return list(result.scalars().all())


async def get_expired_drafts_for_update(
    session: AsyncSession, now: datetime
) -> list[CareProfile]:
    result = await session.execute(
        select(CareProfile)
        .where(
            CareProfile.status == "pending_activation",
            CareProfile.setup_expires_at.is_not(None),
            CareProfile.setup_expires_at <= now,
        )
        .order_by(CareProfile.id.asc())
        .with_for_update()
    )
    return list(result.scalars().all())


async def delete_profile(session: AsyncSession, profile_id: UUID) -> None:
    await session.execute(
        delete(CareProfile)
        .where(CareProfile.id == profile_id)
        .execution_options(synchronize_session=False)
    )


async def get_link_for_user(
    session: AsyncSession,
    profile_id: UUID,
    user_id: UUID,
    *,
    for_update: bool = False,
) -> CompanionLink | None:
    statement = select(CompanionLink).where(
        CompanionLink.care_profile_id == profile_id,
        CompanionLink.user_id == user_id,
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def get_setup_creator_link(
    session: AsyncSession, profile_id: UUID, *, for_update: bool = False
) -> CompanionLink | None:
    statement = select(CompanionLink).where(
        CompanionLink.care_profile_id == profile_id,
        CompanionLink.status == "setup",
        CompanionLink.is_creator.is_(True),
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def get_link_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    link_id: UUID,
    *,
    for_update: bool = False,
) -> CompanionLink | None:
    statement = select(CompanionLink).where(
        CompanionLink.id == link_id,
        CompanionLink.care_profile_id == profile_id,
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def list_companion_links_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    *,
    limit: int,
    offset: int,
) -> tuple[list[tuple[CompanionLink, User]], int]:
    rows_result = await session.execute(
        select(CompanionLink, User)
        .join(User, User.id == CompanionLink.user_id)
        .where(CompanionLink.care_profile_id == profile_id)
        .order_by(CompanionLink.created_at.asc(), CompanionLink.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = [(row[0], row[1]) for row in rows_result.all()]
    count_result = await session.execute(
        select(func.count())
        .select_from(CompanionLink)
        .where(CompanionLink.care_profile_id == profile_id)
    )
    total = int(count_result.scalar_one())
    return rows, total


async def profile_has_active_manager(session: AsyncSession, profile_id: UUID) -> bool:
    result = await session.execute(
        select(func.count())
        .select_from(CompanionLink)
        .where(
            CompanionLink.care_profile_id == profile_id,
            CompanionLink.status == "active",
            CompanionLink.role == "manager",
        )
    )
    return bool(result.scalar_one())


async def list_profiles_for_companion(
    session: AsyncSession,
    user_id: UUID,
    *,
    limit: int,
    offset: int,
) -> tuple[
    list[tuple[CareProfile, CompanionLink, int, bool]],
    int,
]:
    visible_condition = or_(
        and_(
            CareProfile.status == "pending_activation",
            CompanionLink.status == "setup",
            CompanionLink.is_creator.is_(True),
        ),
        and_(
            CareProfile.status == "active",
            CompanionLink.status == "active",
        ),
    )
    manager_link = aliased(CompanionLink)
    manager_exists = (
        select(manager_link.id)
        .where(
            manager_link.care_profile_id == CareProfile.id,
            manager_link.status == "active",
            manager_link.role == "manager",
        )
        .exists()
    )
    rows_result = await session.execute(
        select(
            CareProfile,
            CompanionLink,
            PillBox.size,
            manager_exists.label("has_active_manager"),
        )
        .join(CompanionLink, CompanionLink.care_profile_id == CareProfile.id)
        .join(PillBox, PillBox.care_profile_id == CareProfile.id)
        .where(CompanionLink.user_id == user_id, visible_condition)
        .order_by(CareProfile.created_at.desc(), CareProfile.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = [(row[0], row[1], int(row[2]), bool(row[3])) for row in rows_result.all()]
    count_result = await session.execute(
        select(func.count())
        .select_from(CareProfile)
        .join(CompanionLink, CompanionLink.care_profile_id == CareProfile.id)
        .where(CompanionLink.user_id == user_id, visible_condition)
    )
    total = int(count_result.scalar_one())
    return rows, total
