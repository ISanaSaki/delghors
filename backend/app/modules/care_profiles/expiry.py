from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import service as audit_service
from app.modules.care_profiles import repository as care_repo


async def purge_expired_drafts(db: AsyncSession, *, now: datetime) -> int:
    """Hard-delete pending drafts whose setup link has expired."""
    try:
        expired = await care_repo.get_expired_drafts_for_update(db, now)
        if not expired:
            await db.commit()
            return 0

        expired_ids = [profile.id for profile in expired]
        for profile_id in expired_ids:
            await care_repo.delete_profile(db, profile_id)
            audit_service.write_audit(
                db,
                actor_type="system",
                actor_id=None,
                action="profile.draft_expired",
                care_profile_id=profile_id,
                created_at=now,
            )
        await db.commit()
        return len(expired_ids)
    except Exception:
        await db.rollback()
        raise
