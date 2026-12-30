from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.appointments.models import Appointment


async def list_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    *,
    starts_at_from: datetime | None,
    starts_at_to: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[Appointment], int]:
    filters = [Appointment.care_profile_id == profile_id]
    if starts_at_from is not None:
        filters.append(Appointment.starts_at >= starts_at_from)
    if starts_at_to is not None:
        filters.append(Appointment.starts_at <= starts_at_to)

    rows = await session.execute(
        select(Appointment)
        .where(*filters)
        .order_by(Appointment.starts_at.asc(), Appointment.id.asc())
        .limit(limit)
        .offset(offset)
    )
    count = await session.execute(
        select(func.count()).select_from(Appointment).where(*filters)
    )
    return list(rows.scalars().all()), int(count.scalar_one())


async def get_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    appointment_id: UUID,
    *,
    for_update: bool = False,
) -> Appointment | None:
    statement = select(Appointment).where(
        Appointment.care_profile_id == profile_id,
        Appointment.id == appointment_id,
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def get_next_for_profile(
    session: AsyncSession, profile_id: UUID, *, now: datetime
) -> Appointment | None:
    result = await session.execute(
        select(Appointment)
        .where(
            Appointment.care_profile_id == profile_id,
            Appointment.starts_at >= now,
        )
        .order_by(Appointment.starts_at.asc(), Appointment.id.asc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def delete(session: AsyncSession, appointment: Appointment) -> None:
    await session.delete(appointment)
