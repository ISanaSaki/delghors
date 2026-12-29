from datetime import datetime
from uuid import UUID

from sqlalchemy import (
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


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        CheckConstraint(
            r"username ~ '^[a-z0-9][a-z0-9_.-]{2,31}$'",
            name="username_format",
        ),
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 80",
            name="display_name_length",
        ),
    )

    username: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)


class AuthSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('companion', 'elder')",
            name="actor_type_valid",
        ),
        CheckConstraint(
            "(actor_type = 'companion' AND user_id IS NOT NULL "
            "AND care_profile_id IS NULL) OR "
            "(actor_type = 'elder' AND user_id IS NULL "
            "AND care_profile_id IS NOT NULL)",
            name="actor_reference_valid",
        ),
        UniqueConstraint(
            "refresh_token_hash",
            name="uq_auth_sessions_refresh_token_hash",
        ),
        Index(
            "ix_auth_sessions_elder_active_profile",
            "care_profile_id",
            unique=True,
            postgresql_where=text("actor_type = 'elder' AND revoked_at IS NULL"),
        ),
        Index("ix_auth_sessions_user_id", "user_id"),
        Index(
            "ix_auth_sessions_profile_revoked",
            "care_profile_id",
            "revoked_at",
        ),
    )

    user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    care_profile_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=True,
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    csrf_token_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    device_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )


class ElderLoginChallenge(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "elder_login_challenges"
    __table_args__ = (
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        Index(
            "ix_elder_login_challenges_profile_expires",
            "care_profile_id",
            "expires_at",
        ),
    )

    care_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )
