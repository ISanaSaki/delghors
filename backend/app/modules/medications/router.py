from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.v1.deps import CurrentAuth, DbSession, Now
from app.core.errors import error_responses
from app.modules.medications import service as medications_service
from app.modules.medications.schemas import (
    MedicationCreateRequest,
    MedicationResponse,
    MedicationUpdateRequest,
    PaginatedMedications,
    PaginatedSchedules,
    ScheduleCreateRequest,
    ScheduleResponse,
    ScheduleUpdateRequest,
)

router = APIRouter(
    prefix="/care-profiles",
    tags=["medications", "schedules"],
    responses=error_responses(500),
)


@router.get(
    "/{profile_id}/medications",
    response_model=PaginatedMedications,
    responses=error_responses(401, 403, 404, 422),
)
async def list_medications(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    status_filter: Annotated[
        Literal["active", "archived", "all"], Query(alias="status")
    ] = "active",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedMedications:
    return await medications_service.list_medications(
        db,
        profile_id=profile_id,
        auth=auth,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
        now=now,
    )


@router.post(
    "/{profile_id}/medications",
    response_model=MedicationResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def create_medication(
    profile_id: UUID,
    payload: MedicationCreateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> MedicationResponse:
    return await medications_service.create_medication(
        db, profile_id=profile_id, payload=payload, auth=auth, now=now
    )


@router.get(
    "/{profile_id}/medications/{medication_id}",
    response_model=MedicationResponse,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def get_medication(
    profile_id: UUID,
    medication_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> MedicationResponse:
    return await medications_service.get_medication(
        db,
        profile_id=profile_id,
        medication_id=medication_id,
        auth=auth,
        now=now,
    )


@router.patch(
    "/{profile_id}/medications/{medication_id}",
    response_model=MedicationResponse,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def update_medication(
    profile_id: UUID,
    medication_id: UUID,
    payload: MedicationUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> MedicationResponse:
    return await medications_service.update_medication(
        db,
        profile_id=profile_id,
        medication_id=medication_id,
        payload=payload,
        auth=auth,
        now=now,
    )


@router.delete(
    "/{profile_id}/medications/{medication_id}",
    response_model=MedicationResponse,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def archive_medication(
    profile_id: UUID,
    medication_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> MedicationResponse:
    return await medications_service.archive_medication(
        db,
        profile_id=profile_id,
        medication_id=medication_id,
        auth=auth,
        now=now,
    )


@router.get(
    "/{profile_id}/schedules",
    response_model=PaginatedSchedules,
    responses=error_responses(401, 403, 404, 422),
)
async def list_schedules(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    medication_id: UUID | None = None,
    include_cancelled: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedSchedules:
    return await medications_service.list_schedules(
        db,
        profile_id=profile_id,
        medication_id=medication_id,
        include_cancelled=include_cancelled,
        limit=limit,
        offset=offset,
        auth=auth,
        now=now,
    )


@router.post(
    "/{profile_id}/medications/{medication_id}/schedules",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def create_schedule(
    profile_id: UUID,
    medication_id: UUID,
    payload: ScheduleCreateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ScheduleResponse:
    return await medications_service.create_schedule(
        db,
        profile_id=profile_id,
        medication_id=medication_id,
        payload=payload,
        auth=auth,
        now=now,
    )


@router.patch(
    "/{profile_id}/schedules/{schedule_id}",
    response_model=ScheduleResponse,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def update_schedule(
    profile_id: UUID,
    schedule_id: UUID,
    payload: ScheduleUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ScheduleResponse:
    return await medications_service.update_schedule(
        db,
        profile_id=profile_id,
        schedule_id=schedule_id,
        payload=payload,
        auth=auth,
        now=now,
    )


@router.delete(
    "/{profile_id}/schedules/{schedule_id}",
    response_model=ScheduleResponse,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def cancel_schedule(
    profile_id: UUID,
    schedule_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ScheduleResponse:
    return await medications_service.cancel_schedule(
        db,
        profile_id=profile_id,
        schedule_id=schedule_id,
        auth=auth,
        now=now,
    )
