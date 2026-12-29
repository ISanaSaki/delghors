from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Medication(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "medications"
    __table_args__ = (
        CheckConstraint(
            "compartment_number IS NULL OR compartment_number BETWEEN 1 AND 6",
            name="compartment_range",
        ),
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="status_valid",
        ),
        Index(
            "uq_medications_profile_compartment",
            "care_profile_id",
            "compartment_number",
            unique=True,
            postgresql_where=text("compartment_number IS NOT NULL"),
        ),
        Index(
            "ix_medications_profile_status",
            "care_profile_id",
            "status",
        ),
    )

    care_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    compartment_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="active",
        server_default="active",
    )


class Schedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="date_range_valid",
        ),
        Index(
            "ix_schedules_medication_cancelled",
            "medication_id",
            "cancelled_at",
        ),
    )

    medication_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("medications.id", ondelete="CASCADE"),
        nullable=False,
    )
    dose_amount: Mapped[str] = mapped_column(String(120), nullable=False)
    times: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    weekdays: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
