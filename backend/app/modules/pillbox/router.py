from uuid import UUID

from fastapi import APIRouter

from app.api.v1.deps import CurrentAuth, DbSession, Now
from app.modules.pillbox import service as pillbox_service
from app.modules.pillbox.schemas import (
    PillBoxLayoutUpdateRequest,
    PillBoxSizeUpdateRequest,
    PillBoxView,
)

router = APIRouter(prefix="/care-profiles", tags=["pill-box"])


@router.get("/{profile_id}/pill-box", response_model=PillBoxView)
async def get_pill_box(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> PillBoxView:
    return await pillbox_service.get_pill_box(
        db, profile_id=profile_id, auth=auth, now=now
    )


@router.patch("/{profile_id}/pill-box", response_model=PillBoxView)
async def update_pill_box_size(
    profile_id: UUID,
    payload: PillBoxSizeUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> PillBoxView:
    return await pillbox_service.update_pill_box_size(
        db, profile_id=profile_id, payload=payload, auth=auth, now=now
    )


@router.put("/{profile_id}/pill-box/layout", response_model=PillBoxView)
async def replace_pill_box_layout(
    profile_id: UUID,
    payload: PillBoxLayoutUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> PillBoxView:
    return await pillbox_service.replace_pill_box_layout(
        db, profile_id=profile_id, payload=payload, auth=auth, now=now
    )


@router.post("/{profile_id}/pill-box/acknowledge-layout", response_model=PillBoxView)
async def acknowledge_pill_box_layout(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> PillBoxView:
    return await pillbox_service.acknowledge_pill_box_layout(
        db, profile_id=profile_id, auth=auth, now=now
    )
