from typing import Literal
from uuid import UUID

from pydantic import BaseModel, field_validator
from pydantic_core import PydanticCustomError

from app.core.security import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_PATTERN,
    normalize_username,
)


class CompanionRegisterRequest(BaseModel):
    username: str
    display_name: str
    password: str

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str) -> str:
        normalized = normalize_username(value)
        if not USERNAME_PATTERN.fullmatch(normalized):
            raise PydanticCustomError("invalid_username", "invalid username")
        return normalized

    @field_validator("display_name")
    @classmethod
    def _validate_display_name(cls, value: str) -> str:
        stripped = value.strip()
        if not 1 <= len(stripped) <= 80:
            raise PydanticCustomError("invalid_display_name", "invalid display name")
        return stripped

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        if not PASSWORD_MIN_LENGTH <= len(value) <= PASSWORD_MAX_LENGTH:
            raise PydanticCustomError("invalid_password", "invalid password")
        return value


class CompanionLoginRequest(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return normalize_username(value)


class ElderRedeemRequest(BaseModel):
    challenge_id: str
    code: str


class LogoutRequest(BaseModel):
    confirm_no_manager: bool = False


class UserSummary(BaseModel):
    id: UUID
    username: str
    display_name: str


class ProfileSummary(BaseModel):
    id: UUID
    elder_display_name: str
    status: str


class SessionResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    actor_type: Literal["companion", "elder"]
    session_stage: Literal["full", "consent_pending"]
    user: UserSummary | None
    profile: ProfileSummary | None


class MeResponse(BaseModel):
    actor_type: Literal["companion", "elder"]
    session_stage: Literal["full", "consent_pending"]
    user: UserSummary | None
    profile: ProfileSummary | None
