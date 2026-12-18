"""OIDC access token validation and service authorization."""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientError

from app.core.config import AuthenticationSettings

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def get_authentication_settings() -> AuthenticationSettings:
    return AuthenticationSettings()


@lru_cache(maxsize=1)
def get_jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url, timeout=5)


def validate_access_token(token: str | None) -> dict:
    unauthorized = HTTPException(
        status_code=401,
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


def require_prediction_caller(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> None:
    claims = validate_access_token(credentials.credentials if credentials else None)

    settings = get_authentication_settings()

    resource_access = claims.get("resource_access")

    client_access = (
        resource_access.get(settings.audience) if isinstance(resource_access, dict) else None
    )

    roles = client_access.get("roles") if isinstance(client_access, dict) else None

    if (
        claims.get("azp") != settings.learner_intelligence_client_id
        or not isinstance(roles, list)
        or settings.prediction_role not in roles
    ):
        raise HTTPException(
            status_code=403,
            detail="Learner Intelligence service authorization required",
        )
