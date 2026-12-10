"""Health monitoring endpoints for the Identity and Profile Service."""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Response schema for service liveness."""

    status: str
    service: str


@router.get("/health/live", response_model=HealthResponse)
def liveness() -> HealthResponse:
    """Confirm that the application process is responsive."""
    return HealthResponse(
        status="ok",
        service="identity-profile",
    )
