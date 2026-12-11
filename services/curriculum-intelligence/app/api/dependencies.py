"""Shared API authorization dependencies."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import IdentityProfileSettings
from app.core.security import (
    AuthenticatedIdentity,
    bearer_scheme,
    get_authenticated_identity,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    ActiveAccount,
    IdentityProfileUnavailableError,
    resolve_active_account,
)


def get_active_account(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> ActiveAccount:
    """Resolve an authenticated and active internal account."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return resolve_active_account(
            credentials.credentials,
            IdentityProfileSettings(),
        )

    except AccountAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    except AccountNotInitializedError:
        raise HTTPException(
            status_code=404,
            detail="Account has not been initialized",
        ) from None

    except AccountInactiveError:
        raise HTTPException(
            status_code=403,
            detail="Account is not active",
        ) from None

    except IdentityProfileUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Account authorization unavailable",
        ) from None
