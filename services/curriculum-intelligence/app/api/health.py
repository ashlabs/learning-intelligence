"""Health monitoring endpoints for the Curriculum Intelligence Service."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.dependencies import get_database_session

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Response schema for service health."""

    status: str
    service: str


@router.get("/health/live", response_model=HealthResponse)
def liveness() -> HealthResponse:
    """Confirm that the application process is responsive."""
    return HealthResponse(status="ok", service="curriculum-intelligence")


@router.get(
    "/health/ready",
    response_model=HealthResponse,
    responses={503: {"description": "Service unavailable"}},
)
def readiness(
    session: Annotated[Session, Depends(get_database_session)],
) -> HealthResponse:
    """Confirm that the database is accessible."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("Database readiness check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable"
        ) from None

    return HealthResponse(status="ok", service="curriculum-intelligence")
