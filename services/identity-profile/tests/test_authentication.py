"""Tests for OIDC access token validation."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import AuthenticationSettings
from app.main import create_app

settings = AuthenticationSettings()
endpoint = "/api/v1/identity/me"


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )


@pytest.fixture
def client(signing_key):
    jwks_client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=signing_key.public_key())
    )

    with (
        patch(
            "app.core.security.get_jwks_client",
            return_value=jwks_client,
        ),
        TestClient(create_app()) as test_client,
    ):
        yield test_client


def create_token(signing_key, **overrides):
    """Generate a signed access token for authentication tests."""
    now = datetime.now(UTC)

    claims = {
        "iss": settings.issuer,
        "aud": settings.audience,
        "sub": "test-account-id",
        "typ": "Bearer",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }

    claims.update(overrides)

    return jwt.encode(
        claims,
        signing_key,
        algorithm="RS256",
    )


def test_missing_token(client):
    response = client.get(endpoint)
    assert response.status_code == 401


def test_malformed_token(client):
    response = client.get(
        endpoint,
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert response.status_code == 401


def test_valid_token(client, signing_key):
    token = create_token(signing_key)

    response = client.get(
        endpoint,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "subject": "test-account-id",
        "issuer": settings.issuer,
    }


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://untrusted.example.com"},
        {"aud": "another-service"},
        {"typ": "ID"},
        {"sub": ""},
        {"exp": 1},
    ],
    ids=[
        "wrong-issuer",
        "wrong-audience",
        "id-token",
        "empty-subject",
        "expired-token",
    ],
)
def test_invalid_claims(client, signing_key, overrides):
    token = create_token(signing_key, **overrides)

    response = client.get(
        endpoint,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_invalid_signature(client):
    untrusted_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    token = create_token(untrusted_key)

    response = client.get(
        endpoint,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
