"""Assessment API authorization dependencies."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import IdentityProfileSettings
from app.core.security import (
    bearer_scheme,
    get_authentication_settings,
    validate_access_token,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    ActiveAccount,
    IdentityProfileUnavailableError,
    resolve_active_account,
)


def get_user_access_token(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> str:
    """Require a valid end-user access token."""

    token = credentials.credentials if credentials else None
    claims = validate_access_token(token)

    if claims.get("azp") != get_authentication_settings().web_client_id:
        raise HTTPException(
            status_code=403,
            detail="End-user authorization required",
        )

    assert token is not None
    return token


def get_active_account(
    access_token: Annotated[str, Depends(get_user_access_token)],
) -> ActiveAccount:
    """Require a verified active platform account."""

    try:
        return resolve_active_account(
            access_token,
            IdentityProfileSettings(),
        )
    except AccountAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except AccountInactiveError:
        raise HTTPException(
            status_code=403,
            detail="Account inactive or access denied",
        ) from None
    except AccountNotInitializedError:
        raise HTTPException(
            status_code=404,
            detail="Account not initialized",
        ) from None
    except IdentityProfileUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Account authorization unavailable",
        ) from None
