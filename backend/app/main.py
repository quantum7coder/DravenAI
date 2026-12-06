from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.config import settings
from app.core.security import validate_and_redact_api_keys
from app.db.base import Base
from app.db.session import async_engine
import app.models  # Register all models

#this is a change
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Validate and redact all API keys on startup
    validate_and_redact_api_keys(settings)
    # Initialize tables on startup if in development/testing mode
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await async_engine.dispose()


def create_application() -> FastAPI:
    application = FastAPI(
        title=settings.PROJECT_NAME,
        version="1.0.0",
        description="Backend API for personal chief-of-staff AI agent (daily tasks: electricity/utility bills, calendar, reservations, Q&A).",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_v1_router, prefix=settings.API_V1_STR)

    @application.get("/health", tags=["health"])
    async def health_check():
        return {
            "status": "healthy",
            "project": settings.PROJECT_NAME,
            "environment": settings.ENVIRONMENT,
        }

    return application


app = create_application()
