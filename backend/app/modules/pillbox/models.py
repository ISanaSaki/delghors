from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class PillBox(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "pill_boxes"
    __table_args__ = (
        UniqueConstraint("care_profile_id", name="uq_pill_boxes_profile"),
        CheckConstraint("size IN (2, 4, 6)", name="size_valid"),
        CheckConstraint(
            "layout_acknowledged_by_type IS NULL OR "
            "layout_acknowledged_by_type IN ('companion', 'elder')",
            name="ack_type_valid",
        ),
    )

    care_profile_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("care_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    layout_ack_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    layout_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    layout_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    layout_acknowledged_by_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    layout_acknowledged_by_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
