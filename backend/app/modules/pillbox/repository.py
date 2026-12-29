from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pillbox.models import PillBox


async def get_by_profile_id(session: AsyncSession, profile_id: UUID) -> PillBox | None:
    result = await session.execute(
        select(PillBox).where(PillBox.care_profile_id == profile_id)
    )
    return result.scalar_one_or_none()
