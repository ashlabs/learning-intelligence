"""Application entry point for Predictive Intelligence."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.learning_pace import router as learning_pace_router
from app.core.config import ModelSettings
from app.services.model_runtime import ModelRuntime

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    application.state.model_runtime = None

    try:
        runtime = ModelRuntime.load(ModelSettings().directory)

        application.state.model_runtime = runtime

        logger.info(
            "Model loaded: %s",
            runtime.model_version,
        )

    except Exception:
        logger.exception("Failed to initialize model runtime")

    yield

    application.state.model_runtime = None


def create_app() -> FastAPI:
    application = FastAPI(
        title="Learning Intelligence - Predictive Intelligence Service",
        description="Provides learning pace predictions.",
        version="0.1.0",
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(learning_pace_router)

    return application
