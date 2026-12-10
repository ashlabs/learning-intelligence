"""Account initialization and retrieval endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_identity,
)
from app.database.dependencies import get_database_session
from app.models.account import AccountStatus
from app.schemas.account import AccountResponse
from app.services.account import get_account, initialize_account

router = APIRouter(prefix="/api/v1/accounts", tags=["Accounts"])


@router.post("/me", response_model=AccountResponse)
def initialize_current_account(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> AccountResponse:
    """Initialize or retrieve the authenticated account."""
    account = initialize_account(session, identity)

    if account.status != AccountStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not active",
        )

    return AccountResponse.model_validate(account)


@router.get("/me", response_model=AccountResponse)
def get_current_account(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> AccountResponse:
    """Retrieve the authenticated account."""
    account = get_account(session, identity)

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account has not been initialized",
        )

    if account.status != AccountStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not active",
        )

    return AccountResponse.model_validate(account)
