"""Application entry point for the Assessment Service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.assessment_history import router as assessment_history_router
from app.api.assigned_check import router as assigned_check_router
from app.api.assessment_item import router as assessment_item_router
from app.api.assessment_presentation import router as presentation_router
from app.api.health import router as health_router
from app.api.question_generation import router as question_generation_router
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
        title="Learning Intelligence - Assessment Service",
        description="Manages assessment items, verification and grading.",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(assessment_item_router)
    application.include_router(question_generation_router)
    application.include_router(presentation_router)
    application.include_router(assessment_history_router)
    application.include_router(assigned_check_router)

    return application
