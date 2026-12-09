
from contextlib import asynccontextmanager  # Import lifespan context manager

from fastapi import FastAPI  # Import FastAPI

from app.core.config import settings  # Import application settings
from app.core.redis import redis_client  # Import shared Redis client
from app.api.v1.router import api_router  # Import API routes


@asynccontextmanager
async def lifespan(app: FastAPI):  # Manage application startup and shutdown

    await redis_client.ping()  # Check whether Redis is responding

    yield  # Keep the application running

    await redis_client.aclose()  # Close Redis connection during shutdown


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered personal information and management platform",
    version="1.0.0",
    debug=settings.DEBUG,
    lifespan=lifespan,  # Register startup and shutdown management
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/")
def root():
    return {"message": f"{settings.APP_NAME} backend is running"}
