from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.modules.audit.models import AuditLog


def write_audit(
    session: AsyncSession,
    *,
    actor_type: str,
    actor_id: UUID | None,
    action: str,
    care_profile_id: UUID | None = None,
    target_type: str | None = None,
    target_id: UUID | None = None,
    meta: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> AuditLog:
    """Stage an audit row in the caller's transaction; the caller commits."""
    row = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        care_profile_id=care_profile_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        meta=meta or {},
        created_at=created_at or utc_now(),
    )
    session.add(row)
    return row
