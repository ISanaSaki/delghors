from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utc_now
from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class CareProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "care_profiles"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_activation', 'active')",
            name="status_valid",
        ),
        CheckConstraint(
            "dose_window_minutes BETWEEN 15 AND 240",
            name="window_range",
        ),
        CheckConstraint(
            "snooze_minutes BETWEEN 5 AND 60",
            name="snooze_range",
        ),
        CheckConstraint(
            "snooze_minutes < dose_window_minutes",
            name="snooze_less_than_window",
        ),
        CheckConstraint(
            "char_length(elder_display_name) BETWEEN 1 AND 80",
            name="elder_name_length",
        ),
        CheckConstraint(
            "(status = 'pending_activation' "
            "AND setup_expires_at IS NOT NULL "
            "AND activated_at IS NULL "
            "AND dose_generated_through IS NULL) OR "
            "(status = 'active' "
            "AND setup_expires_at IS NULL "
            "AND activated_at IS NOT NULL "
            "AND dose_generated_through IS NOT NULL "
            "AND dose_generated_through >= activated_at)",
            name="lifecycle_valid",
        ),
    )

    created_by_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False
    )
    elder_display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Tehran",
        server_default="Asia/Tehran",
    )
    dose_window_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60, server_default=text("60")
    )
    snooze_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default=text("15")
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending_activation",
        server_default="pending_activation",
    )
    dose_generated_through: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    setup_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CompanionLink(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "companion_links"
    __table_args__ = (
        UniqueConstraint(
            "care_profile_id",
            "user_id",
            name="uq_companion_links_profile_user",
        ),
        CheckConstraint(
            "role IN ('manager', 'viewer')",
            name="role_valid",
        ),
        CheckConstraint(
            "status IN ('setup', 'active', 'revoked')",
            name="status_valid",
        ),
        Index("ix_companion_links_user_status", "user_id", "status"),
        Index(
            "ix_companion_links_profile_status",
            "care_profile_id",
            "status",
        ),
    )

    care_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    is_creator: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    consent_granted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consent_revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )
