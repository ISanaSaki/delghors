from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.medications import service as medications_service
from app.modules.medications.schemas import MedicationRef
from app.modules.pillbox import repository as pillbox_repo
from app.modules.pillbox.schemas import (
    PillBoxAcknowledgedBy,
    PillBoxCompartment,
    PillBoxView,
)


async def reset_layout_baseline(db: AsyncSession, profile_id: UUID) -> None:
    """Treat the current draft layout as the baseline on activation."""
    box = await pillbox_repo.get_by_profile_id(db, profile_id)
    if box is None:
        return
    box.layout_ack_required = False
    box.layout_changed_at = None
    box.layout_acknowledged_at = None
    box.layout_acknowledged_by_type = None
    box.layout_acknowledged_by_id = None


async def mark_layout_changed(
    db: AsyncSession, profile_id: UUID, *, now: datetime
) -> UUID:
    box = await pillbox_repo.get_by_profile_id(db, profile_id, for_update=True)
    if box is None:
        raise AppError(404, "not_found", "مورد درخواستی پیدا نشد.")
    box.layout_ack_required = True
    box.layout_changed_at = now
    box.layout_acknowledged_at = None
    box.layout_acknowledged_by_type = None
    box.layout_acknowledged_by_id = None
    return box.id


async def get_pillbox_view(db: AsyncSession, profile_id: UUID) -> PillBoxView:
    box = await pillbox_repo.get_by_profile_id(db, profile_id)
    if box is None:
        raise AppError(404, "not_found", "مورد درخواستی پیدا نشد.")

    medications = await medications_service.active_medications_for_profile(
        db, profile_id
    )
    by_compartment = {
        medication.compartment_number: medication
        for medication in medications
        if medication.compartment_number is not None
        and 1 <= medication.compartment_number <= box.size
    }
    compartments = [
        PillBoxCompartment(
            number=number,
            medication=(
                MedicationRef(
                    id=by_compartment[number].id,
                    name=by_compartment[number].name,
                )
                if number in by_compartment
                else None
            ),
        )
        for number in range(1, box.size + 1)
    ]
    outside_box = [
        MedicationRef(id=medication.id, name=medication.name)
        for medication in medications
        if medication.compartment_number is None
    ]
    acknowledged_by = None
    if (
        box.layout_acknowledged_by_type is not None
        and box.layout_acknowledged_by_id is not None
    ):
        acknowledged_by = PillBoxAcknowledgedBy(
            actor_type=box.layout_acknowledged_by_type,  # type: ignore[arg-type]
            id=box.layout_acknowledged_by_id,
        )

    return PillBoxView(
        profile_id=profile_id,
        size=box.size,
        compartments=compartments,
        outside_box=outside_box,
        layout_ack_required=box.layout_ack_required,
        layout_changed_at=box.layout_changed_at,
        layout_acknowledged_at=box.layout_acknowledged_at,
        layout_acknowledged_by=acknowledged_by,
    )
