"""Application entry point for the Identity and Profile Service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.account import router as account_router
from app.api.health import router as health_router
from app.api.identity import router as identity_router
from app.api.learner import router as learner_router
from app.api.learning_context import router as learning_context_router
from app.api.learning_preferences import (
    router as learning_preferences_router,
)
from app.api.school import router as school_router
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
        title="Learning Intelligence - Identity and Profile Service",
        description="Manages identities, profiles, and learning preferences.",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(identity_router)
    application.include_router(account_router)
    application.include_router(school_router)
    application.include_router(learner_router)
    application.include_router(learning_context_router)
    application.include_router(learning_preferences_router)

    return application
