"""Application entry point for the Identity and Profile Service."""

from fastapi import FastAPI

from app.api.health import router as health_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="Learning Intelligence - Identity and Profile Service",
        description="Manages identities, profiles, and learning preferences.",
        version="0.1.0",
    )

    application.include_router(health_router)

    return application
