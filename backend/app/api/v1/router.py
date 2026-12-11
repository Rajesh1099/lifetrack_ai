
from fastapi import APIRouter

from app.api.v1.endpoints import health, auth, users, finance
from app.api.v1.admin import router as admin_router

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(admin_router.router)
api_router.include_router(finance.router)
