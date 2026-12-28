from datetime import datetime
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utc_now
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.modules.auth.service import AuthContext, authenticate_access_token

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_now() -> datetime:
    return utc_now()


Now = Annotated[datetime, Depends(get_now)]
_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_auth(
    db: DbSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    now: Now,
    settings: AppSettings,
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "unauthorized", "برای این کار باید دوباره وارد شوید.")
    return await authenticate_access_token(
        db, credentials.credentials, now=now, settings=settings
    )


CurrentAuth = Annotated[AuthContext, Depends(get_current_auth)]
