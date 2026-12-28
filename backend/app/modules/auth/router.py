from fastapi import APIRouter, Request, Response, status

from app.api.v1.deps import AppSettings, CurrentAuth, DbSession, Now
from app.core.config import Settings
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import (
    CompanionLoginRequest,
    CompanionRegisterRequest,
    MeResponse,
    SessionResponse,
)

REFRESH_COOKIE = "dg_refresh"
CSRF_COOKIE = "dg_csrf"
CSRF_HEADER = "X-CSRF-Token"
REFRESH_COOKIE_PATH = "/api/v1/auth"

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"
    return request.client.host


def _set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    refresh_token: str,
    csrf_token: str,
    max_age: int,
) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=refresh_token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        max_age=max_age,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=CSRF_COOKIE,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )


def _apply_issued_cookies(
    response: Response, issued: auth_service.IssuedSession, settings: Settings
) -> None:
    _set_auth_cookies(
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


@router.post("/companion/login", response_model=SessionResponse)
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


@router.post("/refresh", response_model=SessionResponse)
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


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    db: DbSession,
    now: Now,
    settings: AppSettings,
) -> Response:
    await auth_service.logout_session(
        db,
        refresh_token=request.cookies.get(REFRESH_COOKIE),
        csrf_cookie=request.cookies.get(CSRF_COOKIE),
        csrf_header=request.headers.get(CSRF_HEADER),
        now=now,
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response, settings=settings)
    return response


@router.get("/me", response_model=MeResponse)
async def me(context: CurrentAuth) -> MeResponse:
    return auth_service.me_response(context)
