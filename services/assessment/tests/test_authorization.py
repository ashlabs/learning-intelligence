from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated
from unittest.mock import Mock
from uuid import uuid4

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api import dependencies
from app.api.dependencies import get_active_account
from app.core import security
from app.core.config import AuthenticationSettings
from app.integrations.identity_profile import ActiveAccount

SETTINGS = AuthenticationSettings()
ACCOUNT_ID = uuid4()


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )


def issue_token(signing_key, **overrides):
    now = datetime.now(UTC)

    claims = {
        "sub": str(uuid4()),
        "iss": SETTINGS.issuer,
        "aud": SETTINGS.audience,
        "azp": SETTINGS.web_client_id,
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


@pytest.fixture
def authorized_client(monkeypatch, signing_key):
    jwks_client = Mock()
    jwks_client.get_signing_key_from_jwt.return_value = SimpleNamespace(
        key=signing_key.public_key()
    )

    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda _: jwks_client,
    )
    monkeypatch.setattr(
        security,
        "get_authentication_settings",
        lambda: SETTINGS,
    )
    monkeypatch.setattr(
        dependencies,
        "get_authentication_settings",
        lambda: SETTINGS,
    )

    upstream = Mock(
        return_value=httpx2.Response(
            200,
            json={
                "account_id": str(ACCOUNT_ID),
                "status": "active",
            },
        )
    )
    monkeypatch.setattr(httpx2, "get", upstream)

    application = FastAPI()

    @application.get("/protected")
    def protected(
        account: Annotated[ActiveAccount, Depends(get_active_account)],
    ):
        return {"account_id": account.account_id}

    with TestClient(application) as client:
        yield client, upstream


def test_valid_token(authorized_client, signing_key):
    client, upstream = authorized_client
    token = issue_token(signing_key)

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["account_id"] == str(ACCOUNT_ID)
    upstream.assert_called_once()
    assert upstream.call_args.kwargs["headers"] == {
        "Authorization": f"Bearer {token}",
    }


def test_missing_token(authorized_client):
    client, upstream = authorized_client

    assert client.get("/protected").status_code == 401
    upstream.assert_not_called()


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"aud": "unrelated-api"}, 401),
        ({"iss": "https://untrusted.example"}, 401),
        ({"exp": 1}, 401),
        ({"typ": "ID"}, 401),
        ({"sub": ""}, 401),
        ({"azp": "assessment-service"}, 403),
        ({"azp": None}, 403),
    ],
)
def test_invalid_claims(
    authorized_client,
    signing_key,
    overrides,
    expected_status,
):
    client, upstream = authorized_client
    token = issue_token(signing_key, **overrides)

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == expected_status
    upstream.assert_not_called()


def test_invalid_signature(authorized_client):
    client, upstream = authorized_client

    other_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    token = issue_token(other_key)

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    upstream.assert_not_called()


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [
        (401, 401),
        (403, 403),
        (404, 404),
        (500, 503),
        (503, 503),
    ],
)
def test_account_authorization_failure(
    authorized_client,
    signing_key,
    upstream_status,
    expected_status,
):
    client, upstream = authorized_client
    upstream.return_value = httpx2.Response(upstream_status)

    response = client.get(
        "/protected",
        headers={
            "Authorization": f"Bearer {issue_token(signing_key)}",
        },
    )

    assert response.status_code == expected_status


def test_invalid_account_response(authorized_client, signing_key):
    client, upstream = authorized_client
    upstream.return_value = httpx2.Response(
        200,
        json={"status": "active"},
    )

    response = client.get(
        "/protected",
        headers={
            "Authorization": f"Bearer {issue_token(signing_key)}",
        },
    )

    assert response.status_code == 503


def test_identity_service_unavailable(authorized_client, signing_key):
    client, upstream = authorized_client
    upstream.side_effect = httpx2.ConnectError("Service unavailable")

    response = client.get(
        "/protected",
        headers={
            "Authorization": f"Bearer {issue_token(signing_key)}",
        },
    )

    assert response.status_code == 503
