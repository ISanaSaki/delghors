from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.v1.deps import AppSettings, CurrentAuth, DbSession, Now
from app.core.errors import error_responses
from app.modules.auth.cookies import clear_auth_cookies
from app.modules.care_profiles import companions as companions_service
from app.modules.care_profiles import consent as consent_service
from app.modules.care_profiles import login_codes as login_codes_service
from app.modules.care_profiles import service as care_profiles_service
from app.modules.care_profiles.schemas import (
    CareProfileCreateRequest,
    CareProfileUpdateRequest,
    CompanionLinkView,
    ConsentAcceptResponse,
    ConsentDecisionRequest,
    ConsentRejectResponse,
    ElderConsentResponse,
    ElderLoginCodeResponse,
    PaginatedCareProfiles,
    PaginatedCompanionLinks,
    ProfileDetail,
)

router = APIRouter(
    prefix="/care-profiles",
    tags=["care-profiles"],
    responses=error_responses(500),
)
consent_router = APIRouter(
    prefix="/elder/consent",
    tags=["consent"],
    responses=error_responses(500),
)


@router.get(
    "",
    response_model=PaginatedCareProfiles,
    responses=error_responses(401, 403, 422),
)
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
    responses=error_responses(400, 401, 403, 409, 422),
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


@router.get(
    "/{profile_id}",
    response_model=ProfileDetail,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def get_care_profile(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> ProfileDetail:
    return await care_profiles_service.get_care_profile(
        db, profile_id=profile_id, auth=auth, now=now
    )


@router.patch(
    "/{profile_id}",
    response_model=ProfileDetail,
    responses=error_responses(400, 401, 403, 404, 409, 422),
)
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


@router.post(
    "/{profile_id}/elder-login-codes",
    response_model=ElderLoginCodeResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 429),
)
async def create_elder_login_code(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> ElderLoginCodeResponse:
    return await login_codes_service.create_login_code(
        db, profile_id=profile_id, auth=auth, now=now, settings=settings
    )


@router.get(
    "/{profile_id}/companions",
    response_model=PaginatedCompanionLinks,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def list_companions(
    profile_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedCompanionLinks:
    return await companions_service.list_companions(
        db,
        profile_id=profile_id,
        auth=auth,
        now=now,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{profile_id}/companions/{link_id}/revoke",
    response_model=CompanionLinkView,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def revoke_companion(
    profile_id: UUID,
    link_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> CompanionLinkView:
    return await companions_service.revoke_companion(
        db,
        profile_id=profile_id,
        link_id=link_id,
        auth=auth,
        now=now,
    )


@router.post(
    "/{profile_id}/companions/{link_id}/grant",
    response_model=CompanionLinkView,
    responses=error_responses(401, 403, 404, 409, 422),
)
async def grant_companion(
    profile_id: UUID,
    link_id: UUID,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
) -> CompanionLinkView:
    return await companions_service.grant_companion(
        db,
        profile_id=profile_id,
        link_id=link_id,
        auth=auth,
        now=now,
    )


@consent_router.get(
    "",
    response_model=ElderConsentResponse,
    responses=error_responses(401, 409),
)
async def get_elder_consent(
    auth: CurrentAuth,
    db: DbSession,
) -> ElderConsentResponse:
    return await consent_service.get_consent(db, auth=auth)


@consent_router.post(
    "",
    response_model=ConsentAcceptResponse | ConsentRejectResponse,
    responses=error_responses(400, 401, 409, 422),
)
async def submit_elder_consent(
    payload: ConsentDecisionRequest,
    response: Response,
    auth: CurrentAuth,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> ConsentAcceptResponse | ConsentRejectResponse:
    outcome = await consent_service.submit_consent(db, payload, auth=auth, now=now)
    if outcome.decision == "reject":
        clear_auth_cookies(response, settings=settings)
        return ConsentRejectResponse(decision="reject")
    if outcome.profile is None:
        return ConsentRejectResponse(decision="reject")
    return ConsentAcceptResponse(decision="accept", profile=outcome.profile)
