from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.medications.models import Medication, Schedule


async def list_active_for_profile(
    session: AsyncSession, profile_id: UUID
) -> list[Medication]:
    result = await session.execute(
        select(Medication)
        .where(
            Medication.care_profile_id == profile_id,
            Medication.status == "active",
        )
        .order_by(Medication.name.asc(), Medication.id.asc())
    )
    return list(result.scalars().all())


async def lock_active_for_profile(
    session: AsyncSession, profile_id: UUID
) -> list[Medication]:
    result = await session.execute(
        select(Medication)
        .where(
            Medication.care_profile_id == profile_id,
            Medication.status == "active",
        )
        .order_by(Medication.id.asc())
        .with_for_update()
    )
    return list(result.scalars().all())


async def list_active_schedules_for_profile(
    session: AsyncSession, profile_id: UUID
) -> list[tuple[Medication, Schedule]]:
    result = await session.execute(
        select(Medication, Schedule)
        .join(Schedule, Schedule.medication_id == Medication.id)
        .where(
            Medication.care_profile_id == profile_id,
            Medication.status == "active",
            Schedule.cancelled_at.is_(None),
        )
        .order_by(Medication.id.asc(), Schedule.id.asc())
    )
    return [(row[0], row[1]) for row in result.all()]
