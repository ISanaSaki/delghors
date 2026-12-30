from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pillbox.models import PillBox


async def get_by_profile_id(
    session: AsyncSession, profile_id: UUID, *, for_update: bool = False
) -> PillBox | None:
    statement = select(PillBox).where(PillBox.care_profile_id == profile_id)
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()
