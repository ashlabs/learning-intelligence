"""OIDC access token validation."""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientError
from pydantic import BaseModel

from app.core.config import AuthenticationSettings

bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedIdentity(BaseModel):
    """Identity established through a validated access token."""

    subject: str
    issuer: str


@lru_cache(maxsize=1)
def get_authentication_settings() -> AuthenticationSettings:
    """Return the authentication configuration."""
    return AuthenticationSettings()


@lru_cache(maxsize=1)
def get_jwks_client(jwks_url: str) -> PyJWKClient:
    """Reuse the signing key client and its cache."""
    return PyJWKClient(jwks_url, timeout=5)


def validate_access_token(token: str | None) -> dict:
    """Validate a signed access token and return its claims."""

    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing access token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise unauthorized

    settings = get_authentication_settings()

    try:
        signing_key = get_jwks_client(settings.jwks_url).get_signing_key_from_jwt(token)

        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.audience,
            issuer=settings.issuer,
            options={
                "require": ["exp", "iat", "iss", "sub", "aud", "typ"],
            },
        )

        if claims["typ"] != "Bearer" or not claims["sub"]:
            raise unauthorized

    except InvalidTokenError, PyJWKClientError:
        raise unauthorized from None

    return claims


def get_authenticated_identity(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> AuthenticatedIdentity:
    claims = validate_access_token(credentials.credentials if credentials else None)

    return AuthenticatedIdentity(
        subject=claims["sub"],
        issuer=claims["iss"],
    )
