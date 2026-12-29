from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.v1.deps import AppSettings, CurrentAuth, DbSession, Now
from app.modules.care_profiles import service as care_profiles_service
from app.modules.care_profiles.schemas import (
    CareProfileCreateRequest,
    CareProfileUpdateRequest,
    PaginatedCareProfiles,
    ProfileDetail,
)

router = APIRouter(prefix="/care-profiles", tags=["care-profiles"])


@router.get("", response_model=PaginatedCareProfiles)
async def list_care_profiles(
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedCareProfiles:
    return await care_profiles_service.list_care_profiles(
        db, auth=auth, limit=limit, offset=offset, now=now
    )


@router.post(
    "",
    response_model=ProfileDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_care_profile(
    payload: CareProfileCreateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> ProfileDetail:
    return await care_profiles_service.create_care_profile(
        db, payload, auth=auth, now=now, settings=settings
    )


@router.get("/{profile_id}", response_model=ProfileDetail)
async def get_care_profile(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ProfileDetail:
    return await care_profiles_service.get_care_profile(
        db, profile_id=profile_id, auth=auth, now=now
    )


@router.patch("/{profile_id}", response_model=ProfileDetail)
async def update_care_profile(
    profile_id: UUID,
    payload: CareProfileUpdateRequest,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ProfileDetail:
    return await care_profiles_service.update_care_profile(
        db, profile_id=profile_id, payload=payload, auth=auth, now=now
    )
