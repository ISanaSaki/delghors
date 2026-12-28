from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class DoseEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dose_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'confirmed', 'unconfirmed', "
            "'unknown', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'confirmed' "
            "AND confirmation_timing IS NOT NULL "
            "AND confirmation_timing IN ('on_time', 'late') "
            "AND confirmed_at IS NOT NULL "
            "AND pre_confirm_status IS NOT NULL "
            "AND pre_confirm_status IN ('scheduled', 'unconfirmed', "
            "'unknown')) OR "
            "(status <> 'confirmed' "
            "AND confirmation_timing IS NULL "
            "AND confirmed_at IS NULL "
            "AND pre_confirm_status IS NULL)",
            name="confirmation_consistency",
        ),
        CheckConstraint(
            "snooze_count BETWEEN 0 AND 1",
            name="snooze_count_range",
        ),
        CheckConstraint(
            "(snooze_count = 1) = (snoozed_until IS NOT NULL)",
            name="snoozed_until_consistency",
        ),
        Index(
            "uq_dose_events_schedule_scheduled_active",
            "schedule_id",
            "scheduled_at",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
        Index(
            "ix_dose_events_profile_local_date",
            "care_profile_id",
            "scheduled_local_date",
        ),
        Index(
            "ix_dose_events_profile_scheduled_at",
            "care_profile_id",
            "scheduled_at",
        ),
        Index(
            "ix_dose_events_profile_status_deadline",
            "care_profile_id",
            "status",
            "deadline_at",
        ),
        Index(
            "ix_dose_events_profile_status_late_until",
            "care_profile_id",
            "status",
            "late_until_at",
        ),
        Index(
            "ix_dose_events_medication_scheduled_at",
            "medication_id",
            "scheduled_at",
        ),
        Index(
            "ix_dose_events_profile_status_scheduled_at",
            "care_profile_id",
            "status",
            "scheduled_at",
        ),
        Index(
            "ix_dose_events_profile_status_confirmed_at",
            "care_profile_id",
            "status",
            "confirmed_at",
        ),
    )

    care_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    medication_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("medications.id", ondelete="CASCADE"),
        nullable=False,
    )
    schedule_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("schedules.id", ondelete="CASCADE"),
        nullable=False,
    )
    dose_amount: Mapped[str] = mapped_column(String(120), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    scheduled_local_date: Mapped[date] = mapped_column(Date, nullable=False)
    scheduled_local_time: Mapped[time] = mapped_column(Time, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="scheduled")
    confirmation_timing: Mapped[str | None] = mapped_column(String(16), nullable=True)
    pre_confirm_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    snooze_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    late_until_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    first_presented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    snooze_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
