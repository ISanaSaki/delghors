from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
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


async def list_active_schedules_for_profiles(
    session: AsyncSession, profile_ids: list[UUID]
) -> list[tuple[Medication, Schedule]]:
    if not profile_ids:
        return []
    result = await session.execute(
        select(Medication, Schedule)
        .join(Schedule, Schedule.medication_id == Medication.id)
        .where(
            Medication.care_profile_id.in_(profile_ids),
            Medication.status == "active",
            Schedule.cancelled_at.is_(None),
        )
        .order_by(
            Medication.care_profile_id.asc(),
            Medication.id.asc(),
            Schedule.id.asc(),
        )
    )
    return [(row[0], row[1]) for row in result.all()]


async def get_medication_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    medication_id: UUID,
    *,
    for_update: bool = False,
) -> Medication | None:
    statement = select(Medication).where(
        Medication.id == medication_id,
        Medication.care_profile_id == profile_id,
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def list_medications_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    *,
    status: str,
    limit: int,
    offset: int,
) -> tuple[list[Medication], int]:
    filters = [Medication.care_profile_id == profile_id]
    if status != "all":
        filters.append(Medication.status == status)
    rows_result = await session.execute(
        select(Medication)
        .where(*filters)
        .order_by(Medication.name.asc(), Medication.id.asc())
        .limit(limit)
        .offset(offset)
    )
    count_result = await session.execute(
        select(func.count()).select_from(Medication).where(*filters)
    )
    return list(rows_result.scalars().all()), int(count_result.scalar_one())


async def list_schedules_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    *,
    medication_id: UUID | None,
    include_cancelled: bool,
    limit: int,
    offset: int,
) -> tuple[list[Schedule], int]:
    filters = [Medication.care_profile_id == profile_id]
    if medication_id is not None:
        filters.append(Schedule.medication_id == medication_id)
    if not include_cancelled:
        filters.append(Schedule.cancelled_at.is_(None))
    rows_result = await session.execute(
        select(Schedule)
        .join(Medication, Medication.id == Schedule.medication_id)
        .where(*filters)
        .order_by(
            Medication.name.asc(),
            Schedule.id.asc(),
            Schedule.created_at.asc(),
        )
        .limit(limit)
        .offset(offset)
    )
    count_result = await session.execute(
        select(func.count())
        .select_from(Schedule)
        .join(Medication, Medication.id == Schedule.medication_id)
        .where(*filters)
    )
    return list(rows_result.scalars().all()), int(count_result.scalar_one())


async def get_schedule(
    session: AsyncSession,
    schedule_id: UUID,
    *,
    for_update: bool = False,
) -> Schedule | None:
    statement = select(Schedule).where(Schedule.id == schedule_id)
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def get_schedule_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    schedule_id: UUID,
    *,
    for_update: bool = False,
) -> Schedule | None:
    statement = (
        select(Schedule)
        .join(Medication, Medication.id == Schedule.medication_id)
        .where(
            Schedule.id == schedule_id,
            Medication.care_profile_id == profile_id,
        )
    )
    if for_update:
        statement = statement.with_for_update(of=Schedule)
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def list_non_cancelled_schedules_for_medication(
    session: AsyncSession,
    medication_id: UUID,
    *,
    exclude_schedule_id: UUID | None = None,
) -> list[Schedule]:
    statement = select(Schedule).where(
        Schedule.medication_id == medication_id,
        Schedule.cancelled_at.is_(None),
    )
    if exclude_schedule_id is not None:
        statement = statement.where(Schedule.id != exclude_schedule_id)
    statement = statement.order_by(Schedule.id.asc())
    result = await session.execute(statement)
    return list(result.scalars().all())


async def cancel_schedules_for_medication(
    session: AsyncSession,
    medication_id: UUID,
    *,
    now: datetime,
) -> None:
    await session.execute(
        update(Schedule)
        .where(
            Schedule.medication_id == medication_id,
            Schedule.cancelled_at.is_(None),
        )
        .values(cancelled_at=now, updated_at=now)
        .execution_options(synchronize_session=False)
    )


async def cancel_future_scheduled_for_schedule(
    session: AsyncSession,
    schedule_id: UUID,
    *,
    now: datetime,
) -> None:
    from app.modules.doses.models import DoseEvent

    await session.execute(
        update(DoseEvent)
        .where(
            DoseEvent.schedule_id == schedule_id,
            DoseEvent.status == "scheduled",
            DoseEvent.scheduled_at > now,
        )
        .values(status="cancelled", updated_at=now)
        .execution_options(synchronize_session=False)
    )


async def cancel_future_scheduled_for_medication(
    session: AsyncSession,
    medication_id: UUID,
    *,
    now: datetime,
) -> None:
    from app.modules.doses.models import DoseEvent

    await session.execute(
        update(DoseEvent)
        .where(
            DoseEvent.medication_id == medication_id,
            DoseEvent.status == "scheduled",
            DoseEvent.scheduled_at > now,
        )
        .values(status="cancelled", updated_at=now)
        .execution_options(synchronize_session=False)
    )
