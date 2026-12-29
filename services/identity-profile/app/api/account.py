"""Account initialization and retrieval endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_identity,
)
from app.database.dependencies import get_database_session
from app.models.account import Account, AccountStatus
from app.schemas.account import AccountPersonaResponse, AccountResponse
from app.services.account import deactivate_account, get_account, initialize_account
from app.services.persona import list_account_personas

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


@router.get("/me/personas", response_model=list[AccountPersonaResponse])
def retrieve_current_account_personas(
    session: Annotated[Session, Depends(get_database_session)],
    account: Annotated[Account, Depends(get_active_account)],
) -> list[AccountPersonaResponse]:
    """Discover available personas for the current authenticated account."""
    return list_account_personas(session, account)


@router.delete("/me", status_code=204)
def deactivate_current_account(
    session: Annotated[Session, Depends(get_database_session)],
    account: Annotated[Account, Depends(get_active_account)],
):
    """Deactivate the authenticated account."""
    try:
        deactivate_account(session, account)

        return Response(status_code=204)

    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error
