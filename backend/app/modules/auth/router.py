from fastapi import APIRouter, Request, Response, status

from app.api.v1.deps import AppSettings, CurrentAuth, DbSession, Now
from app.core.errors import error_responses
from app.modules.auth import service as auth_service
from app.modules.auth.cookies import (
    CSRF_COOKIE,
    CSRF_HEADER,
    REFRESH_COOKIE,
    clear_auth_cookies,
    set_auth_cookies,
)
from app.modules.auth.schemas import (
    CompanionLoginRequest,
    CompanionRegisterRequest,
    ElderRedeemRequest,
    LogoutRequest,
    MeResponse,
    SessionResponse,
)

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses=error_responses(500),
)


def _client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"
    return request.client.host


def _apply_issued_cookies(
    response: Response, issued: auth_service.IssuedSession, settings: AppSettings
) -> None:
    set_auth_cookies(
        response,
        settings=settings,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
        max_age=issued.refresh_max_age,
    )


@router.post(
    "/companion/register",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 409, 422, 429),
)
async def register_companion(
    payload: CompanionRegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> SessionResponse:
    issued = await auth_service.register_companion(
        db, payload, ip=_client_ip(request), now=now, settings=settings
    )
    _apply_issued_cookies(response, issued, settings)
    return issued.response


@router.post(
    "/companion/login",
    response_model=SessionResponse,
    responses=error_responses(400, 401, 422, 429),
)
async def login_companion(
    payload: CompanionLoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> SessionResponse:
    issued = await auth_service.login_companion(
        db, payload, ip=_client_ip(request), now=now, settings=settings
    )
    _apply_issued_cookies(response, issued, settings)
    return issued.response


@router.post(
    "/elder/redeem",
    response_model=SessionResponse,
    responses=error_responses(400, 401, 409, 422, 429),
)
async def redeem_elder_code(
    payload: ElderRedeemRequest,
    request: Request,
    response: Response,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> SessionResponse:
    issued = await auth_service.redeem_elder_code(
        db, payload, ip=_client_ip(request), now=now, settings=settings
    )
    _apply_issued_cookies(response, issued, settings)
    return issued.response


@router.post(
    "/refresh",
    response_model=SessionResponse,
    responses=error_responses(401, 403),
)
async def refresh(
    request: Request,
    response: Response,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> SessionResponse:
    issued = await auth_service.refresh_session(
        db,
        refresh_token=request.cookies.get(REFRESH_COOKIE),
        csrf_cookie=request.cookies.get(CSRF_COOKIE),
        csrf_header=request.headers.get(CSRF_HEADER),
        now=now,
        settings=settings,
    )
    _apply_issued_cookies(response, issued, settings)
    return issued.response


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 403, 409, 422),
)
async def logout(
    request: Request,
    db: DbSession,
    now: Now,
    settings: AppSettings,
    payload: LogoutRequest | None = None,
) -> Response:
    await auth_service.logout_session(
        db,
        refresh_token=request.cookies.get(REFRESH_COOKIE),
        csrf_cookie=request.cookies.get(CSRF_COOKIE),
        csrf_header=request.headers.get(CSRF_HEADER),
        confirm_no_manager=bool(payload and payload.confirm_no_manager),
        now=now,
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings=settings)
    return response


@router.get("/me", response_model=MeResponse, responses=error_responses(401))
async def me(context: CurrentAuth) -> MeResponse:
    return auth_service.me_response(context)
