from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.doses.models import DoseEvent
from app.modules.medications.models import Medication

_INSERT_CHUNK_SIZE = 500


async def insert_events_no_conflict(
    session: AsyncSession, rows: list[dict[str, Any]]
) -> None:
    if not rows:
        return
    statement = pg_insert(DoseEvent).on_conflict_do_nothing(
        index_elements=["schedule_id", "scheduled_at"],
        index_where=text("status <> 'cancelled'"),
    )
    for index in range(0, len(rows), _INSERT_CHUNK_SIZE):
        await session.execute(statement, rows[index : index + _INSERT_CHUNK_SIZE])


async def cancel_future_scheduled(
    session: AsyncSession, profile_id: UUID, *, now: datetime
) -> None:
    await session.execute(
        update(DoseEvent)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status == "scheduled",
            DoseEvent.scheduled_at > now,
        )
        .values(status="cancelled", updated_at=now)
        .execution_options(synchronize_session=False)
    )


async def list_future_scheduled(
    session: AsyncSession, profile_id: UUID, *, now: datetime
) -> list[DoseEvent]:
    result = await session.execute(
        select(DoseEvent)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status == "scheduled",
            DoseEvent.scheduled_at > now,
        )
        .order_by(DoseEvent.scheduled_at.asc(), DoseEvent.id.asc())
    )
    return list(result.scalars().all())


async def get_event_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    event_id: UUID,
    *,
    for_update: bool = False,
) -> DoseEvent | None:
    statement = select(DoseEvent).where(
        DoseEvent.care_profile_id == profile_id,
        DoseEvent.id == event_id,
    )
    if for_update:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def resolve_overdue_for_profile(
    session: AsyncSession, profile_id: UUID, *, now: datetime
) -> None:
    await session.execute(
        update(DoseEvent)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status == "scheduled",
            DoseEvent.deadline_at <= now,
        )
        .values(
            status=case(
                (DoseEvent.first_presented_at.is_not(None), "unconfirmed"),
                else_="unknown",
            ),
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )


async def list_today_and_carry_over(
    session: AsyncSession,
    profile_id: UUID,
    *,
    local_today: date,
    now: datetime,
) -> list[tuple[DoseEvent, Medication]]:
    carry_over = and_(
        DoseEvent.scheduled_local_date < local_today,
        or_(
            and_(DoseEvent.status == "scheduled", DoseEvent.deadline_at > now),
            and_(
                DoseEvent.status == "confirmed",
                DoseEvent.confirmed_at.is_not(None),
                DoseEvent.confirmed_at >= now - timedelta(minutes=2),
            ),
        ),
    )
    result = await session.execute(
        select(DoseEvent, Medication)
        .join(Medication, Medication.id == DoseEvent.medication_id)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status != "cancelled",
            or_(DoseEvent.scheduled_local_date == local_today, carry_over),
        )
        .order_by(DoseEvent.scheduled_at.asc(), DoseEvent.id.asc())
    )
    return [(row[0], row[1]) for row in result.all()]


async def list_overdue_for_profile(
    session: AsyncSession,
    profile_id: UUID,
    *,
    local_today: date,
    now: datetime,
) -> list[tuple[DoseEvent, Medication]]:
    result = await session.execute(
        select(DoseEvent, Medication)
        .join(Medication, Medication.id == DoseEvent.medication_id)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.scheduled_local_date < local_today,
            DoseEvent.status.in_(("unconfirmed", "unknown")),
            DoseEvent.late_until_at >= now,
        )
        .order_by(DoseEvent.scheduled_at.asc(), DoseEvent.id.asc())
    )
    return [(row[0], row[1]) for row in result.all()]


async def non_cancelled_event_keys(
    session: AsyncSession,
    profile_id: UUID,
    *,
    start: datetime,
    end: datetime,
) -> set[tuple[UUID, datetime]]:
    result = await session.execute(
        select(DoseEvent.medication_id, DoseEvent.scheduled_at).where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status != "cancelled",
            DoseEvent.scheduled_at > start,
            DoseEvent.scheduled_at < end,
        )
    )
    return {(row[0], row[1].astimezone(UTC)) for row in result.all()}


async def confirmed_events_in_range(
    session: AsyncSession,
    profile_id: UUID,
    *,
    start: datetime,
    end: datetime,
) -> list[tuple[UUID, datetime]]:
    result = await session.execute(
        select(DoseEvent.medication_id, DoseEvent.confirmed_at)
        .where(
            DoseEvent.care_profile_id == profile_id,
            DoseEvent.status == "confirmed",
            DoseEvent.scheduled_at >= start,
            DoseEvent.scheduled_at < end,
        )
        .order_by(DoseEvent.confirmed_at.asc(), DoseEvent.id.asc())
    )
    return [
        (row[0], row[1].astimezone(UTC)) for row in result.all() if row[1] is not None
    ]
