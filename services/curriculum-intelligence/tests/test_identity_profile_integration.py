"""Tests for cross-service account authorization."""

from unittest.mock import patch
from uuid import uuid4

import httpx2
import pytest

from app.core.config import IdentityProfileSettings
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    IdentityProfileUnavailableError,
    resolve_active_account,
)

CLIENT = "app.integrations.identity_profile.httpx2.get"


@pytest.fixture
def settings():
    return IdentityProfileSettings(
        base_url="http://identity-profile:8000",
        timeout=5,
    )


def test_resolve_active_account(settings):
    account_id = uuid4()

    response = httpx2.Response(
        200,
        json={
            "account_id": str(account_id),
            "status": "active",
        },
    )

    with patch(CLIENT, return_value=response) as request:
        account = resolve_active_account("test-token", settings)

    assert account.account_id == account_id
    assert account.status == "active"

    request.assert_called_once_with(
        "http://identity-profile:8000/api/v1/accounts/me",
        headers={"Authorization": "Bearer test-token"},
        timeout=5,
        follow_redirects=False,
        trust_env=False,
    )


@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [
        (401, AccountAuthenticationError),
        (403, AccountInactiveError),
        (404, AccountNotInitializedError),
        (302, IdentityProfileUnavailableError),
        (429, IdentityProfileUnavailableError),
        (500, IdentityProfileUnavailableError),
        (503, IdentityProfileUnavailableError),
    ],
)
def test_account_resolution_errors(settings, status_code, expected_error):
    response = httpx2.Response(status_code)

    with (
        patch(CLIENT, return_value=response),
        pytest.raises(expected_error),
    ):
        resolve_active_account("test-token", settings)


@pytest.mark.parametrize(
    "error",
    [
        httpx2.ConnectError("Connection refused"),
        httpx2.ReadTimeout("Request timed out"),
    ],
)
def test_identity_profile_unavailable(settings, error):
    with (
        patch(CLIENT, side_effect=error),
        pytest.raises(IdentityProfileUnavailableError),
    ):
        resolve_active_account("test-token", settings)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"account_id": "invalid-uuid", "status": "active"},
        {"account_id": str(uuid4()), "status": "suspended"},
        {"account_id": str(uuid4()), "status": "deactivated"},
        {"account_id": str(uuid4())},
    ],
)
def test_invalid_account_response(settings, payload):
    response = httpx2.Response(200, json=payload)

    with (
        patch(CLIENT, return_value=response),
        pytest.raises(IdentityProfileUnavailableError),
    ):
        resolve_active_account("test-token", settings)


def test_invalid_json_response(settings):
    response = httpx2.Response(
        200,
        content=b"Invalid JSON",
    )

    with (
        patch(CLIENT, return_value=response),
        pytest.raises(IdentityProfileUnavailableError),
    ):
        resolve_active_account("test-token", settings)
