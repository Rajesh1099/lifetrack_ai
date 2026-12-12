from fastapi import APIRouter

from app.api.v1.endpoints.financial_profile import router as financial_profile_router
from app.api.v1.endpoints.income_sources import router as income_sources_router
from app.api.v1.endpoints.income_records import router as income_records_router
from app.api.v1.endpoints.business_expenses import router as business_expenses_router

router = APIRouter(prefix="/finance", tags=["Finance"])

router.include_router(financial_profile_router)
router.include_router(income_sources_router)
router.include_router(income_records_router)
router.include_router(business_expenses_router)