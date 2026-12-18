"""Predictive Intelligence health monitoring."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    status: str
    service: str


@router.get("/health/live")
def liveness() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service="predictive-intelligence",
    )


@router.get("/health/ready")
def readiness(request: Request) -> HealthResponse:
    if getattr(request.app.state, "model_runtime", None) is None:
        raise HTTPException(
            status_code=503,
            detail="Model unavailable",
        )

    return HealthResponse(
        status="ok",
        service="predictive-intelligence",
    )
