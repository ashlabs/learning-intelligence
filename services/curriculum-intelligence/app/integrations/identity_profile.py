"""Client for Identity and Profile service authorization."""

from typing import Literal
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError

from app.core.config import IdentityProfileSettings


class ActiveAccount(BaseModel):
    """Verified active account returned by Identity and Profile."""

    account_id: UUID
    status: Literal["active"]


class AccountNotInitializedError(Exception):
    """The authenticated account has not been initialized."""


class AccountInactiveError(Exception):
    """The authenticated account is not active."""


class AccountAuthenticationError(Exception):
    """Identity and Profile rejected the access token."""


class IdentityProfileUnavailableError(Exception):
    """Account authorization could not be verified."""


def resolve_active_account(
    access_token: str,
    settings: IdentityProfileSettings,
) -> ActiveAccount:
    """Resolve an active account through the service API."""
    url = f"{settings.base_url.rstrip('/')}/api/v1/accounts/me"

    try:
        response = httpx2.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

    except httpx2.RequestError:
        raise IdentityProfileUnavailableError("Identity and Profile service unavailable") from None

    match response.status_code:
        case 401:
            raise AccountAuthenticationError()
        case 403:
            raise AccountInactiveError()
        case 404:
            raise AccountNotInitializedError()
        case 200:
            try:
                return ActiveAccount.model_validate(response.json())
            except ValueError, ValidationError:
                raise IdentityProfileUnavailableError("Invalid account response") from None
        case _:
            raise IdentityProfileUnavailableError("Account authorization could not be verified")
