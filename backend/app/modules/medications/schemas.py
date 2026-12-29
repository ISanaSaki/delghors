import re
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, StrictInt, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.core.serialization import UtcDatetime

_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _clean_medication_name(value: str | None) -> str:
    if value is None:
        raise PydanticCustomError("invalid_medication_name", "invalid medication name")
    stripped = value.strip()
    if not 1 <= len(stripped) <= 120:
        raise PydanticCustomError("invalid_medication_name", "invalid medication name")
    return stripped


def _clean_notes(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > 1000:
        raise PydanticCustomError(
            "invalid_medication_notes", "invalid medication notes"
        )
    return value


def _clean_dose_amount(value: str | None) -> str:
    if value is None:
        raise PydanticCustomError("invalid_dose_amount", "invalid dose amount")
    stripped = value.strip()
    if not 1 <= len(stripped) <= 80:
        raise PydanticCustomError("invalid_dose_amount", "invalid dose amount")
    return stripped


def _clean_times(value: list[str] | None) -> list[str]:
    if value is None:
        raise PydanticCustomError("invalid_times", "invalid times")
    if not 1 <= len(value) <= 12:
        raise PydanticCustomError("invalid_times", "invalid times")
    for item in value:
        if not _TIME_PATTERN.fullmatch(item):
            raise PydanticCustomError("invalid_time", "invalid time")
    if len(set(value)) != len(value):
        raise PydanticCustomError("invalid_times", "invalid times")
    return sorted(value)


def _clean_weekdays(value: list[int] | None) -> list[int]:
    if value is None:
        raise PydanticCustomError("invalid_weekdays", "invalid weekdays")
    if not value or len(set(value)) != len(value):
        raise PydanticCustomError("invalid_weekdays", "invalid weekdays")
    if any(weekday < 1 or weekday > 7 for weekday in value):
        raise PydanticCustomError("invalid_weekdays", "invalid weekdays")
    return sorted(value)


class MedicationRef(BaseModel):
    id: UUID
    name: str


class PaginationMeta(BaseModel):
    limit: int
    offset: int
    total: int


class MedicationResponse(BaseModel):
    id: UUID
    care_profile_id: UUID
    name: str
    notes: str | None
    compartment_number: int | None
    status: Literal["active", "archived"]
    created_at: UtcDatetime
    updated_at: UtcDatetime


class PaginatedMedications(BaseModel):
    items: list[MedicationResponse]
    meta: PaginationMeta


class MedicationCreateRequest(BaseModel):
    name: str
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return _clean_medication_name(value)

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _clean_notes(value)


class MedicationUpdateRequest(BaseModel):
    name: str | None = None
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str:
        return _clean_medication_name(value)

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _clean_notes(value)


class ScheduleResponse(BaseModel):
    id: UUID
    medication_id: UUID
    dose_amount: str
    times: list[str]
    weekdays: list[StrictInt]
    start_date: date
    end_date: date | None
    cancelled_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class PaginatedSchedules(BaseModel):
    items: list[ScheduleResponse]
    meta: PaginationMeta


class ScheduleCreateRequest(BaseModel):
    dose_amount: str
    times: list[str]
    weekdays: list[StrictInt]
    start_date: date
    end_date: date | None = None
    confirm_duplicate_today: bool = False

    @field_validator("dose_amount")
    @classmethod
    def _validate_dose_amount(cls, value: str) -> str:
        return _clean_dose_amount(value)

    @field_validator("times")
    @classmethod
    def _validate_times(cls, value: list[str]) -> list[str]:
        return _clean_times(value)

    @field_validator("weekdays")
    @classmethod
    def _validate_weekdays(cls, value: list[StrictInt]) -> list[int]:
        return _clean_weekdays(value)

    @field_validator("end_date")
    @classmethod
    def _validate_end_date(
        cls, value: date | None, info: ValidationInfo
    ) -> date | None:
        start_date = info.data.get("start_date")
        if value is not None and start_date is not None and value < start_date:
            raise PydanticCustomError("invalid_date_range", "invalid date range")
        return value


class ScheduleUpdateRequest(BaseModel):
    dose_amount: str | None = None
    times: list[str] | None = None
    weekdays: list[StrictInt] | None = None
    start_date: date | None = None
    end_date: date | None = None
    confirm_duplicate_today: bool = False

    @field_validator("dose_amount")
    @classmethod
    def _validate_dose_amount(cls, value: str | None) -> str:
        return _clean_dose_amount(value)

    @field_validator("times")
    @classmethod
    def _validate_times(cls, value: list[str] | None) -> list[str]:
        return _clean_times(value)

    @field_validator("weekdays")
    @classmethod
    def _validate_weekdays(cls, value: list[StrictInt] | None) -> list[int]:
        return _clean_weekdays(value)

    @field_validator("start_date")
    @classmethod
    def _validate_start_date(cls, value: date | None) -> date:
        if value is None:
            raise PydanticCustomError("invalid_start_date", "invalid start date")
        return value

    @field_validator("end_date")
    @classmethod
    def _validate_end_date(
        cls, value: date | None, info: ValidationInfo
    ) -> date | None:
        start_date = info.data.get("start_date")
        if value is not None and start_date is not None and value < start_date:
            raise PydanticCustomError("invalid_date_range", "invalid date range")
        return value
