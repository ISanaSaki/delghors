from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, field_validator
from pydantic_core import PydanticCustomError

from app.core.serialization import UtcDatetime


def _clean_required(value: str | None, *, code: str, maximum: int) -> str:
    if value is None:
        raise PydanticCustomError(code, "invalid appointment field")
    stripped = value.strip()
    if not 1 <= len(stripped) <= maximum:
        raise PydanticCustomError(code, "invalid appointment field")
    return stripped


def _validate_optional(value: str | None, *, code: str, maximum: int) -> str | None:
    if value is not None and len(value) > maximum:
        raise PydanticCustomError(code, "invalid appointment field")
    return value


def _utc_datetime(value: datetime | None) -> datetime:
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise PydanticCustomError(
            "invalid_appointment_datetime", "appointment datetime requires an offset"
        )
    return value.astimezone(UTC)


class AppointmentResponse(BaseModel):
    id: UUID
    care_profile_id: UUID
    doctor_name: str
    specialty: str | None
    location: str | None
    starts_at: UtcDatetime
    notes: str | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class AppointmentListMeta(BaseModel):
    limit: int
    offset: int
    total: int


class PaginatedAppointments(BaseModel):
    items: list[AppointmentResponse]
    meta: AppointmentListMeta


class AppointmentCreateRequest(BaseModel):
    doctor_name: str
    specialty: str | None = None
    location: str | None = None
    starts_at: datetime
    notes: str | None = None

    @field_validator("doctor_name")
    @classmethod
    def _validate_doctor_name(cls, value: str) -> str:
        return _clean_required(value, code="invalid_doctor_name", maximum=120)

    @field_validator("specialty")
    @classmethod
    def _validate_specialty(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_specialty", maximum=120)

    @field_validator("location")
    @classmethod
    def _validate_location(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_location", maximum=200)

    @field_validator("starts_at")
    @classmethod
    def _validate_starts_at(cls, value: datetime) -> datetime:
        return _utc_datetime(value)

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_appointment_notes", maximum=1000)


class AppointmentUpdateRequest(BaseModel):
    doctor_name: str | None = None
    specialty: str | None = None
    location: str | None = None
    starts_at: datetime | None = None
    notes: str | None = None

    @field_validator("doctor_name")
    @classmethod
    def _validate_doctor_name(cls, value: str | None) -> str:
        return _clean_required(value, code="invalid_doctor_name", maximum=120)

    @field_validator("specialty")
    @classmethod
    def _validate_specialty(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_specialty", maximum=120)

    @field_validator("location")
    @classmethod
    def _validate_location(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_location", maximum=200)

    @field_validator("starts_at")
    @classmethod
    def _validate_starts_at(cls, value: datetime | None) -> datetime:
        return _utc_datetime(value)

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _validate_optional(value, code="invalid_appointment_notes", maximum=1000)
