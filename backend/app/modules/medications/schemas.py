from uuid import UUID

from pydantic import BaseModel


class MedicationRef(BaseModel):
    id: UUID
    name: str
