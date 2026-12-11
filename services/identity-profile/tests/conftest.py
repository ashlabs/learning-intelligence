"""Shared test configuration and fixtures."""

import pytest


@pytest.fixture(autouse=True)
def configure_test_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Provide isolated database configuration for unit tests."""
    monkeypatch.setenv(
        "IDENTITY_PROFILE_DB_APP_PASSWORD",
        "unit-test-password",
    )
