"""Application entry point for the Curriculum Intelligence Service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.canonical_skill import router as canonical_skill_router
from app.api.curriculum import router as curriculum_router
from app.api.curriculum_association import router as association_router
from app.api.curriculum_source import router as curriculum_source_router
from app.api.health import router as health_router
from app.api.identity import router as identity_router
from app.core.config import DatabaseSettings
from app.database.connection import (
    create_database_engine,
    create_session_factory,
)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage application-level database resources."""

    settings = DatabaseSettings()
    engine = create_database_engine(settings)

    try:
        application.state.database_engine = engine
        application.state.session_factory = create_session_factory(engine)
        yield
    finally:
        engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    application = FastAPI(
        title="Learning Intelligence - Curriculum Intelligence Service",
        description=(
            "Manages curricula, learning objectives, prerequisites, and canonical skill mappings."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(identity_router)
    application.include_router(canonical_skill_router)
    application.include_router(curriculum_router)
    application.include_router(curriculum_source_router)
    application.include_router(association_router)

    return application
