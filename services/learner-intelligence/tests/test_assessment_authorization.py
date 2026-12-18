from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.security import (
    get_authenticated_assessment_service,
    get_authentication_settings,
    get_delegated_user_token,
)


@pytest.fixture
def signed_token(monkeypatch):
    key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    monkeypatch.setattr(
        "app.core.security.get_jwks_client",
        lambda url: SimpleNamespace(
            get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key())
        ),
    )

    settings = get_authentication_settings()

    def sign(**overrides):
        now = datetime.now(UTC)

        claims = {
            "sub": "test-service",
            "iss": settings.issuer,
            "aud": settings.audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "typ": "Bearer",
            "azp": settings.assessment_client_id,
            "resource_access": {
                settings.audience: {"roles": [settings.assessment_submission_role]}
            },
        }

        claims.update(overrides)

        return jwt.encode(claims, key, algorithm="RS256")

    return sign


def credentials(token):
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )


def test_trusted_assessment_service(signed_token):
    identity = get_authenticated_assessment_service(credentials(signed_token()))

    assert identity.subject == "test-service"


@pytest.mark.parametrize(
    "overrides",
    [
        {"azp": "learning-intelligence-web"},
        {"resource_access": {}},
        {"azp": "untrusted-service"},
    ],
)
def test_untrusted_service_rejected(signed_token, overrides):
    with pytest.raises(HTTPException) as error:
        get_authenticated_assessment_service(credentials(signed_token(**overrides)))

    assert error.value.status_code == 403


def test_incorrect_audience_rejected(signed_token):
    with pytest.raises(HTTPException) as error:
        get_authenticated_assessment_service(credentials(signed_token(aud="another-api")))

    assert error.value.status_code == 401


def test_valid_delegated_user_token(signed_token):
    token = signed_token(
        sub="test-user",
        azp="learning-intelligence-web",
        resource_access={},
    )

    assert get_delegated_user_token(f"Bearer {token}") == token


def test_service_token_cannot_be_delegated_user_token(signed_token):
    with pytest.raises(HTTPException) as error:
        get_delegated_user_token(f"Bearer {signed_token()}")

    assert error.value.status_code == 403


def test_missing_delegated_token():
    with pytest.raises(HTTPException) as error:
        get_delegated_user_token(None)

    assert error.value.status_code == 401
