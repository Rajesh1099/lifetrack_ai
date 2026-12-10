from fastapi import APIRouter  # Import FastAPI router functionality

from app.api.v1.endpoints import health, auth,users  # Import health and authentication endpoints
from app.api.v1.admin import router as admin_router

api_router = APIRouter()  # Create the main API router

api_router.include_router(health.router)  # Register health endpoints
api_router.include_router(auth.router)  # Register authentication endpoints
api_router.include_router(users.router)  # Register user endpoints
api_router.include_router(admin_router.router) #admin access