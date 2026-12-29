from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.medications import repository as medications_repo
from app.modules.medications.models import Medication, Schedule


async def active_medications_for_profile(
    db: AsyncSession, profile_id: UUID
) -> list[Medication]:
    return await medications_repo.list_active_for_profile(db, profile_id)


async def lock_active_medications(
    db: AsyncSession, profile_id: UUID
) -> list[Medication]:
    return await medications_repo.lock_active_for_profile(db, profile_id)


async def active_schedules_for_profile(
    db: AsyncSession, profile_id: UUID
) -> list[tuple[Medication, Schedule]]:
    return await medications_repo.list_active_schedules_for_profile(db, profile_id)
