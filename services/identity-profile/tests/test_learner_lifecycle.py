"""Tests for learner profile and lifecycle endpoints."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus

LEARNER_ID = uuid4()
ENDPOINT = f"/api/v1/learners/{LEARNER_ID}"
SERVICE = "app.api.learner.update_learner"


@pytest.fixture
def client():
    """Provide an authenticated test client."""
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: Account(
        account_id=uuid4(),
        status=AccountStatus.ACTIVE,
    )

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def create_learner_record(status):
    """Construct a synthetic learner response."""
    now = datetime.now(UTC)

    return Learner(
        learner_id=LEARNER_ID,
        display_name="Updated Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        status=status,
        created_at=now,
        updated_at=now,
    )


def test_update_learner_profile(client):
    with patch(
        SERVICE,
        return_value=create_learner_record(LearnerStatus.ACTIVE),
    ):
        response = client.patch(
            ENDPOINT,
            json={"display_name": "Updated Learner"},
        )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Updated Learner"


@pytest.mark.parametrize("status", ["archived", "active"])
def test_learner_lifecycle_transition(client, status):
    with patch(
        SERVICE,
        return_value=create_learner_record(LearnerStatus(status)),
    ):
        response = client.patch(
            ENDPOINT,
            json={"status": status},
        )

    assert response.status_code == 200
    assert response.json()["status"] == status


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (LookupError("Learner not found"), 404),
        (PermissionError("Operation not permitted"), 403),
        (ValueError("Learner is not active"), 409),
    ],
)
def test_learner_update_errors(client, error, expected_status):
    with patch(SERVICE, side_effect=error):
        response = client.patch(
            ENDPOINT,
            json={"status": "archived"},
        )

    assert response.status_code == expected_status


def test_unauthenticated_learner_update():
    with TestClient(create_app()) as client:
        response = client.patch(
            ENDPOINT,
            json={"status": "archived"},
        )

    assert response.status_code == 401
