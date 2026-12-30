from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.core.serialization import UtcDatetime
from app.modules.medications.schemas import MedicationRef


class PillBoxCompartment(BaseModel):
    number: int
    medication: MedicationRef | None


class PillBoxAcknowledgedBy(BaseModel):
    actor_type: Literal["elder", "companion"]
    id: UUID


class PillBoxView(BaseModel):
    profile_id: UUID
    size: int
    compartments: list[PillBoxCompartment]
    outside_box: list[MedicationRef]
    layout_ack_required: bool
    layout_changed_at: UtcDatetime | None
    layout_acknowledged_at: UtcDatetime | None
    layout_acknowledged_by: PillBoxAcknowledgedBy | None


class PillBoxSizeUpdateRequest(BaseModel):
    size: int


class PillBoxLayoutAssignment(BaseModel):
    compartment_number: int
    medication_id: UUID


class PillBoxLayoutUpdateRequest(BaseModel):
    assignments: list[PillBoxLayoutAssignment]
