from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.v1.deps import CurrentAuth, DbSession, Now
from app.core.errors import error_responses
from app.modules.appointments import service as appointments_service
from app.modules.appointments.schemas import (
    AppointmentCreateRequest,
    AppointmentResponse,
    AppointmentUpdateRequest,
    PaginatedAppointments,
)

router = APIRouter(
    prefix="/care-profiles",
    tags=["appointments"],
    responses=error_responses(500),
)


@router.get(
    "/{profile_id}/appointments",
    response_model=PaginatedAppointments,
    responses=error_responses(401, 403, 404, 422),
)
async def list_appointments(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    starts_at_from: Annotated[datetime | None, Query(alias="from")] = None,
    starts_at_to: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedAppointments:
    return await appointments_service.list_appointments(
        db,
        profile_id=profile_id,
        auth=auth,
        starts_at_from=starts_at_from,
        starts_at_to=starts_at_to,
        limit=limit,
        offset=offset,
        now=now,
    )


@router.post(
    "/{profile_id}/appointments",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def create_appointment(
    profile_id: UUID,
    payload: AppointmentCreateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> AppointmentResponse:
    return await appointments_service.create_appointment(
        db, profile_id=profile_id, payload=payload, auth=auth, now=now
    )


@router.patch(
    "/{profile_id}/appointments/{appointment_id}",
    response_model=AppointmentResponse,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
async def update_appointment(
    profile_id: UUID,
    appointment_id: UUID,
    payload: AppointmentUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> AppointmentResponse:
    return await appointments_service.update_appointment(
        db,
        profile_id=profile_id,
        appointment_id=appointment_id,
        payload=payload,
        auth=auth,
        now=now,
    )


@router.delete(
    "/{profile_id}/appointments/{appointment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def delete_appointment(
    profile_id: UUID,
    appointment_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> Response:
    await appointments_service.delete_appointment(
        db,
        profile_id=profile_id,
        appointment_id=appointment_id,
        auth=auth,
        now=now,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
