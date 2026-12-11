"""Tests for active-account authorization dependencies."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.dependencies import get_active_account
from app.core.security import AuthenticatedIdentity
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    ActiveAccount,
    IdentityProfileUnavailableError,
)

RESOLVER = "app.api.dependencies.resolve_active_account"


@pytest.fixture
def identity():
    return AuthenticatedIdentity(
        subject="test-subject",
        issuer="http://test-issuer",
    )


@pytest.fixture
def credentials():
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials="test-token",
    )


def test_active_account(identity, credentials):
    expected = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    with patch(RESOLVER, return_value=expected):
        account = get_active_account(identity, credentials)

    assert account == expected


def test_missing_credentials(identity):
    with (
        patch(RESOLVER) as resolver,
        pytest.raises(HTTPException) as error,
    ):
        get_active_account(identity, None)

    assert error.value.status_code == 401
    resolver.assert_not_called()


@pytest.mark.parametrize(
    ("exception", "expected_status"),
    [
        (AccountAuthenticationError(), 401),
        (AccountInactiveError(), 403),
        (AccountNotInitializedError(), 404),
        (IdentityProfileUnavailableError(), 503),
    ],
)
def test_authorization_error_mapping(identity, credentials, exception, expected_status):
    with (
        patch(RESOLVER, side_effect=exception),
        pytest.raises(HTTPException) as error,
    ):
        get_active_account(identity, credentials)

    assert error.value.status_code == expected_status
