from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.timezones import get_timezone, local_day_bounds_utc
from app.modules.appointments import repository as appointments_repo
from app.modules.auth.service import AuthContext
from app.modules.care_profiles import repository as care_repo
from app.modules.doses import generation
from app.modules.doses import repository as doses_repo
from app.modules.doses import service as doses_service
from app.modules.doses.models import DoseEvent
from app.modules.doses.schemas import (
    DoseResponse,
    ElderTodayProfile,
    ElderTodayResponse,
    ElderTodayWarnings,
    NextAppointment,
)
from app.modules.medications.models import Medication
from app.modules.pillbox import service as pillbox_service

_PROFILE_NOT_ACTIVE_MESSAGE = "این پروفایل هنوز فعال نشده است."
_FORBIDDEN_MESSAGE = "اجازه‌ی این کار را ندارید."


def _unauthorized() -> AppError:
    return AppError(401, "unauthorized", "برای این کار باید دوباره وارد شوید.")


async def get_elder_today(
    db: AsyncSession, *, auth: AuthContext, now: datetime
) -> ElderTodayResponse:
    if auth.actor_type != "elder":
        raise AppError(403, "forbidden", _FORBIDDEN_MESSAGE)
    if auth.profile is None:
        raise _unauthorized()
    if auth.session_stage != "full":
        raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)

    profile = await care_repo.get_profile_for_update(db, auth.profile.id)
    if profile is None or profile.status != "active":
        raise AppError(409, "profile_not_active", _PROFILE_NOT_ACTIVE_MESSAGE)

    await generation.run_generation_profile(db, profile, now=now)
    await doses_repo.resolve_overdue_for_profile(db, profile.id, now=now)

    tz = get_timezone(profile.timezone)
    local_now = now.astimezone(tz)
    local_today = local_now.date()
    day_start, next_day_start = local_day_bounds_utc(local_today, tz)

    today_events = await doses_repo.list_today_and_carry_over(
        db, profile.id, local_today=local_today, now=now
    )
    overdue_events = await doses_repo.list_overdue_for_profile(
        db, profile.id, local_today=local_today, now=now
    )
    confirmed_events = await doses_repo.confirmed_events_in_range(
        db, profile.id, start=day_start, end=next_day_start
    )
    confirmed_by_medication: dict[UUID, list[datetime]] = {}
    for medication_id, confirmed_at in confirmed_events:
        confirmed_by_medication.setdefault(medication_id, []).append(confirmed_at)

    def build_response(
        event_medication_rows: list[tuple[DoseEvent, Medication]],
    ) -> list[DoseResponse]:
        responses: list[DoseResponse] = []
        for event, medication in event_medication_rows:
            responses.append(
                doses_service.build_dose_response(
                    event,
                    medication,
                    confirmed_by_medication.get(medication.id, []),
                    now=now,
                )
            )
        return responses

    box = await pillbox_service.get_pillbox_view(db, profile.id)
    has_active_manager = await care_repo.profile_has_active_manager(db, profile.id)
    appointment = await appointments_repo.get_next_for_profile(db, profile.id, now=now)
    result = ElderTodayResponse(
        server_time=now,
        profile=ElderTodayProfile(
            id=profile.id,
            elder_display_name=profile.elder_display_name,
            timezone=profile.timezone,
            local_date=local_today,
            local_time=local_now.time().replace(tzinfo=None),
        ),
        box=box,
        warnings=ElderTodayWarnings(no_active_manager=not has_active_manager),
        doses=build_response(today_events),
        overdue=build_response(overdue_events),
        next_appointment=(
            NextAppointment(
                id=appointment.id,
                doctor_name=appointment.doctor_name,
                starts_at=appointment.starts_at,
                specialty=appointment.specialty,
                location=appointment.location,
            )
            if appointment is not None
            else None
        ),
    )
    await db.commit()
    return result
