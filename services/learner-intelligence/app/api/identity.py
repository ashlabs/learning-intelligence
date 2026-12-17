"""Authenticated identity endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_identity,
)

router = APIRouter(prefix="/api/v1/identity", tags=["Identity"])


@router.get("/me", response_model=AuthenticatedIdentity)
def get_current_identity(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
) -> AuthenticatedIdentity:
    """Return the authenticated account identity."""
    return identity
