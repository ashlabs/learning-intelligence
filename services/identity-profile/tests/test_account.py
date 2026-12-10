"""Tests for account initialization and retrieval APIs."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_identity,
)
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus

ENDPOINT = "/api/v1/accounts/me"


@pytest.fixture
def account():
    """Create a synthetic account for API testing."""
    now = datetime.now(UTC)

    return Account(
        account_id=uuid4(),
        identity_provider_issuer="http://test-issuer",
        identity_provider_subject="test-subject",
        status=AccountStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def client():
    """Provide an authenticated test client."""
    application = create_app()

    application.dependency_overrides[get_authenticated_identity] = lambda: AuthenticatedIdentity(
        issuer="http://test-issuer",
        subject="test-subject",
    )

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def test_initialize_account(client, account):
    with patch(
        "app.api.account.initialize_account",
        return_value=account,
    ):
        response = client.post(ENDPOINT)

    assert response.status_code == 200
    assert response.json()["account_id"] == str(account.account_id)
    assert response.json()["status"] == "active"


def test_retrieve_account(client, account):
    with patch(
        "app.api.account.get_account",
        return_value=account,
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert response.json()["account_id"] == str(account.account_id)


def test_account_not_initialized(client):
    with patch(
        "app.api.account.get_account",
        return_value=None,
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 404


@pytest.mark.parametrize(
    "account_status",
    [AccountStatus.SUSPENDED, AccountStatus.DEACTIVATED],
)
@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("GET", "get_account"),
        ("POST", "initialize_account"),
    ],
)
def test_inactive_account(client, account, account_status, method, operation):
    account.status = account_status

    with patch(
        f"app.api.account.{operation}",
        return_value=account,
    ):
        response = client.request(method, ENDPOINT)

    assert response.status_code == 403


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_unauthenticated_account_request(method):
    with TestClient(create_app()) as client:
        response = client.request(method, ENDPOINT)

    assert response.status_code == 401
