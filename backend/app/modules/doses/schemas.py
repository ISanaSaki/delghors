from datetime import date, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.core.serialization import UtcDatetime
from app.modules.medications.schemas import MedicationRef
from app.modules.pillbox.schemas import PillBoxView


class DoseResponse(BaseModel):
    id: UUID
    medication: MedicationRef
    schedule_id: UUID
    dose_amount: str
    compartment_number: int | None
    scheduled_at: UtcDatetime
    scheduled_local_date: date
    scheduled_local_time: time
    status: Literal["scheduled", "confirmed", "unconfirmed", "unknown", "cancelled"]
    confirmation_timing: Literal["on_time", "late"] | None
    confirmed_at: UtcDatetime | None
    first_presented_at: UtcDatetime | None
    deadline_at: UtcDatetime
    late_until_at: UtcDatetime
    snooze_count: int
    snoozed_until: UtcDatetime | None
    can_confirm: bool
    can_confirm_late: bool
    can_snooze: bool
    can_undo_confirm: bool
    undo_until: UtcDatetime | None
    confirmed_times_today: list[UtcDatetime]


class ElderTodayProfile(BaseModel):
    id: UUID
    elder_display_name: str
    timezone: str
    local_date: date
    local_time: time


class ElderTodayWarnings(BaseModel):
    no_active_manager: bool


class NextAppointment(BaseModel):
    id: UUID
    doctor_name: str
    starts_at: UtcDatetime
    specialty: str | None
    location: str | None


class ElderTodayResponse(BaseModel):
    server_time: UtcDatetime
    profile: ElderTodayProfile
    box: PillBoxView
    warnings: ElderTodayWarnings
    doses: list[DoseResponse]
    overdue: list[DoseResponse]
    next_appointment: NextAppointment | None
