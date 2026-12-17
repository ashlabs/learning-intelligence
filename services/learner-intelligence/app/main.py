"""Application entry point for the Learner Intelligence Service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.curriculum_progress import router as curriculum_progress_router
from app.api.health import router as health_router
from app.api.identity import router as identity_router
from app.api.learner_skill import router as learner_skill_router
from app.api.learning_interaction import router as learning_interaction_router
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
        title="Learning Intelligence - Learner Intelligence Service",
        description="Manages learner evidence and canonical skill progress.",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(identity_router)
    application.include_router(learner_skill_router)
    application.include_router(curriculum_progress_router)
    application.include_router(learning_interaction_router)

    return application
