from typing import Literal
from uuid import UUID

from pydantic import BaseModel, field_validator
from pydantic_core import PydanticCustomError

from app.core.serialization import UtcDatetime
from app.core.timezones import get_timezone
from app.modules.pillbox.schemas import PillBoxView


def _clean_elder_display_name(value: str) -> str:
    stripped = value.strip()
    if not 1 <= len(stripped) <= 80:
        raise PydanticCustomError(
            "invalid_elder_display_name", "invalid elder display name"
        )
    return stripped


def _clean_timezone(value: str) -> str:
    stripped = value.strip()
    try:
        get_timezone(stripped)
    except ValueError:
        raise PydanticCustomError("invalid_timezone", "invalid timezone") from None
    return stripped


class CareProfileCreateRequest(BaseModel):
    elder_display_name: str
    timezone: str = "Asia/Tehran"
    pill_box_size: int = 4

    @field_validator("elder_display_name")
    @classmethod
    def _validate_elder_display_name(cls, value: str) -> str:
        return _clean_elder_display_name(value)

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        return _clean_timezone(value)

    @field_validator("pill_box_size")
    @classmethod
    def _validate_pill_box_size(cls, value: int) -> int:
        if value not in (2, 4, 6):
            raise PydanticCustomError("invalid_pill_box_size", "invalid box size")
        return value


class CareProfileUpdateRequest(BaseModel):
    elder_display_name: str | None = None
    timezone: str | None = None
    dose_window_minutes: int | None = None
    snooze_minutes: int | None = None
    confirm_duplicate_today: bool = False

    @field_validator("elder_display_name")
    @classmethod
    def _validate_elder_display_name(cls, value: str | None) -> str:
        if value is None:
            raise PydanticCustomError(
                "invalid_elder_display_name", "invalid elder display name"
            )
        return _clean_elder_display_name(value)

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str:
        if value is None:
            raise PydanticCustomError("invalid_timezone", "invalid timezone")
        return _clean_timezone(value)

    @field_validator("dose_window_minutes")
    @classmethod
    def _validate_dose_window(cls, value: int | None) -> int:
        if value is None or not 15 <= value <= 240:
            raise PydanticCustomError("invalid_dose_window", "invalid dose window")
        return value

    @field_validator("snooze_minutes")
    @classmethod
    def _validate_snooze(cls, value: int | None) -> int:
        if value is None or not 5 <= value <= 60:
            raise PydanticCustomError("invalid_snooze", "invalid snooze")
        return value


class CareProfileResponse(BaseModel):
    id: UUID
    elder_display_name: str
    timezone: str
    dose_window_minutes: int
    snooze_minutes: int
    status: Literal["pending_activation", "active"]
    setup_expires_at: UtcDatetime | None
    activated_at: UtcDatetime | None
    has_active_manager: bool
    no_manager_warning: bool
    created_at: UtcDatetime
    updated_at: UtcDatetime


class CareProfileListItem(BaseModel):
    id: UUID
    elder_display_name: str
    timezone: str
    status: Literal["pending_activation", "active"]
    setup_expires_at: UtcDatetime | None
    pill_box_size: int
    link_id: UUID
    role: Literal["manager", "viewer"]
    link_status: Literal["setup", "active"]
    is_creator: bool
    has_active_manager: bool
    no_manager_warning: bool
    created_at: UtcDatetime


class ProfileAccess(BaseModel):
    actor_type: Literal["companion", "elder"]
    role: Literal["manager", "viewer"] | None
    link_id: UUID | None
    link_status: Literal["setup", "active"] | None
    is_creator: bool


class ProfileDetail(BaseModel):
    profile: CareProfileResponse
    box: PillBoxView
    access: ProfileAccess


class PaginationMeta(BaseModel):
    limit: int
    offset: int
    total: int


class PaginatedCareProfiles(BaseModel):
    items: list[CareProfileListItem]
    meta: PaginationMeta


class ElderLoginCodeResponse(BaseModel):
    challenge_id: UUID
    code: str
    expires_at: UtcDatetime
    login_url: str
    qr_payload: str


class ConsentDecisionRequest(BaseModel):
    decision: Literal["accept", "reject"]


class ConsentProfileSummary(BaseModel):
    id: UUID
    elder_display_name: str


class ConsentCompanionSummary(BaseModel):
    id: UUID
    username: str
    display_name: str


class ElderConsentResponse(BaseModel):
    profile: ConsentProfileSummary
    companion: ConsentCompanionSummary
    requested_role: Literal["manager"]
    permissions: list[str]
    notice: str


class ConsentAcceptResponse(BaseModel):
    decision: Literal["accept"]
    profile: CareProfileResponse


class ConsentRejectResponse(BaseModel):
    decision: Literal["reject"]


class CompanionSummary(BaseModel):
    id: UUID
    username: str
    display_name: str


class CompanionLinkView(BaseModel):
    id: UUID
    care_profile_id: UUID
    companion: CompanionSummary
    role: Literal["manager", "viewer"]
    status: Literal["setup", "active", "revoked"]
    is_creator: bool
    consent_granted_at: UtcDatetime | None
    consent_revoked_at: UtcDatetime | None
    created_at: UtcDatetime


class PaginatedCompanionLinks(BaseModel):
    items: list[CompanionLinkView]
    meta: PaginationMeta
