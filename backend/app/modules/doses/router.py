from uuid import UUID

from fastapi import APIRouter

from app.api.v1.deps import CurrentAuth, DbSession, Now
from app.modules.doses import service as doses_service
from app.modules.doses import today as today_service
from app.modules.doses.schemas import DoseResponse, ElderTodayResponse

router = APIRouter(prefix="/elder/doses", tags=["doses"])
today_router = APIRouter(prefix="/elder", tags=["elder"])


@today_router.get("/today", response_model=ElderTodayResponse)
async def get_elder_today(
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ElderTodayResponse:
    return await today_service.get_elder_today(db, auth=auth, now=now)


@router.post("/{dose_id}/present", response_model=DoseResponse)
async def present_dose(
    dose_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> DoseResponse:
    return await doses_service.present_dose(db, dose_id=dose_id, auth=auth, now=now)


@router.post("/{dose_id}/snooze", response_model=DoseResponse)
async def snooze_dose(
    dose_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> DoseResponse:
    return await doses_service.snooze_dose(db, dose_id=dose_id, auth=auth, now=now)


@router.post("/{dose_id}/confirm", response_model=DoseResponse)
async def confirm_dose(
    dose_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> DoseResponse:
    return await doses_service.confirm_dose(db, dose_id=dose_id, auth=auth, now=now)


@router.post("/{dose_id}/undo-confirm", response_model=DoseResponse)
async def undo_confirm_dose(
    dose_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> DoseResponse:
    return await doses_service.undo_confirm_dose(
        db, dose_id=dose_id, auth=auth, now=now
    )
