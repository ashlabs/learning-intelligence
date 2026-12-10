"""Shared API authorization dependencies."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_identity,
)
from app.database.dependencies import get_database_session
from app.models.account import Account, AccountStatus
from app.services.account import get_account


def get_active_account(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> Account:
    """Resolve an authenticated and active internal account."""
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

    return account
