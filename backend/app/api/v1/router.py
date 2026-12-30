from fastapi import APIRouter

from app.modules.appointments.router import router as appointments_router
from app.modules.auth.router import router as auth_router
from app.modules.care_profiles.router import consent_router
from app.modules.care_profiles.router import router as care_profiles_router
from app.modules.doses.router import router as doses_router
from app.modules.doses.router import today_router
from app.modules.medications.router import router as medications_router
from app.modules.pillbox.router import router as pillbox_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(appointments_router)
api_router.include_router(care_profiles_router)
api_router.include_router(consent_router)
api_router.include_router(medications_router)
api_router.include_router(pillbox_router)
api_router.include_router(doses_router)
api_router.include_router(today_router)
