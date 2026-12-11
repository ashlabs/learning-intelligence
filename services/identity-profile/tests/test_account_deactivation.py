"""Tests for account deactivation and access revocation."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.services.account import deactivate_account

ACCOUNT_ID = uuid4()
ENDPOINT = "/api/v1/accounts/me"


@pytest.fixture
def account():
    """Construct an active account."""
    return Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )


@pytest.fixture
def client(account):
    """Provide an authenticated test client."""
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: account

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def test_deactivate_account_endpoint(client):
    with patch("app.api.account.deactivate_account") as operation:
        response = client.delete(ENDPOINT)

    assert response.status_code == 204
    assert response.content == b""
    operation.assert_called_once()


def test_deactivate_missing_account(client):
    with patch(
        "app.api.account.deactivate_account",
        side_effect=LookupError("Account not found"),
    ):
        response = client.delete(ENDPOINT)

    assert response.status_code == 404


def test_unauthenticated_deactivation():
    with TestClient(create_app()) as client:
        response = client.delete(ENDPOINT)

    assert response.status_code == 401


def test_deactivation_changes_account_status(account):
    session = MagicMock()
    session.scalar.return_value = account

    deactivate_account(session, account)

    assert account.status == AccountStatus.DEACTIVATED
    session.execute.assert_called_once()
    session.commit.assert_called_once()
    session.rollback.assert_not_called()


def test_already_deactivated_account(account):
    account.status = AccountStatus.DEACTIVATED

    session = MagicMock()
    session.scalar.return_value = account

    deactivate_account(session, account)

    session.execute.assert_not_called()
    session.commit.assert_not_called()


def test_missing_account_rolls_back(account):
    session = MagicMock()
    session.scalar.return_value = None

    with pytest.raises(LookupError):
        deactivate_account(session, account)

    session.rollback.assert_called_once()
    session.commit.assert_not_called()


def test_revocation_failure_rolls_back(account):
    session = MagicMock()
    session.scalar.return_value = account
    session.execute.side_effect = RuntimeError("Database operation failed")

    with pytest.raises(RuntimeError):
        deactivate_account(session, account)

    session.rollback.assert_called_once()
    session.commit.assert_not_called()


def test_commit_failure_rolls_back(account):
    session = MagicMock()
    session.scalar.return_value = account
    session.commit.side_effect = RuntimeError("Database commit failed")

    with pytest.raises(RuntimeError):
        deactivate_account(session, account)

    session.rollback.assert_called_once()
