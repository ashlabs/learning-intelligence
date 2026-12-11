"""Tests for learner access retrieval and API authorization."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)

LEARNER_ID = uuid4()
ACCOUNT_ID = uuid4()

ENDPOINT = f"/api/v1/learners/{LEARNER_ID}/access"
SERVICE = "app.api.learner.list_learner_access"


@pytest.fixture
def client():
    """Provide an authenticated test client."""
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def create_relationship(role, status):
    """Construct a synthetic learner access relationship."""
    now = datetime.now(UTC)

    return LearnerAccess(
        learner_access_id=uuid4(),
        account_id=ACCOUNT_ID,
        learner_id=LEARNER_ID,
        role=role,
        status=status,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.parametrize("role", [LearnerRole.PARENT, LearnerRole.STUDENT])
def test_retrieve_access(client, role):
    relationship = create_relationship(role, LearnerAccessStatus.ACTIVE)

    with patch(SERVICE, return_value=[relationship]) as operation:
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["role"] == role.value
    assert response.json()[0]["account_id"] == str(ACCOUNT_ID)
    operation.assert_called_once()


def test_multiple_access_relationships(client):
    relationships = [
        create_relationship(
            LearnerRole.PARENT,
            LearnerAccessStatus.ACTIVE,
        ),
        create_relationship(
            LearnerRole.STUDENT,
            LearnerAccessStatus.REVOKED,
        ),
    ]

    with patch(SERVICE, return_value=relationships):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert len(response.json()) == 2
    assert response.json()[1]["status"] == "revoked"


def test_inaccessible_learner(client):
    with patch(
        SERVICE,
        side_effect=LookupError("Learner not found"),
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 404


def test_invalid_learner_identifier(client):
    response = client.get("/api/v1/learners/invalid-uuid/access")

    assert response.status_code == 422


def test_unauthenticated_access_retrieval():
    with TestClient(create_app()) as client:
        response = client.get(ENDPOINT)

    assert response.status_code == 401


def test_sensitive_identity_attributes_not_exposed(client):
    relationship = create_relationship(
        LearnerRole.PARENT,
        LearnerAccessStatus.ACTIVE,
    )

    with patch(SERVICE, return_value=[relationship]):
        response = client.get(ENDPOINT)

    assert response.status_code == 200

    assert set(response.json()[0]) == {
        "learner_access_id",
        "account_id",
        "learner_id",
        "role",
        "status",
        "created_at",
        "updated_at",
    }
