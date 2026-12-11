"""Tests for learning context APIs and request validation."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learning_context import (
    LearningContext,
    LearningContextStatus,
    LearningContextType,
)

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()
ENDPOINT = f"/api/v1/learners/{LEARNER_ID}/contexts"

VALID_REQUEST = {
    "display_name": "School Mathematics",
    "context_type": "school",
    "provider_name": "Test School",
}


@pytest.fixture
def learning_context():
    """Create a synthetic learning context."""
    now = datetime.now(UTC)

    return LearningContext(
        context_id=CONTEXT_ID,
        learner_id=LEARNER_ID,
        display_name="School Mathematics",
        context_type=LearningContextType.SCHOOL,
        provider_name="Test School",
        description=None,
        status=LearningContextStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def client():
    """Provide an authenticated active-account test client."""
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: Account(
        account_id=uuid4(),
        status=AccountStatus.ACTIVE,
    )

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def test_create_context(client, learning_context):
    with patch(
        "app.api.learning_context.create_learning_context",
        return_value=learning_context,
    ) as operation:
        response = client.post(ENDPOINT, json=VALID_REQUEST)

    assert response.status_code == 201
    assert response.json()["context_id"] == str(CONTEXT_ID)
    assert response.json()["learner_id"] == str(LEARNER_ID)
    operation.assert_called_once()
    assert operation.call_args.kwargs["learner_id"] == LEARNER_ID


def test_list_contexts(client, learning_context):
    with patch(
        "app.api.learning_context.list_learning_contexts",
        return_value=[learning_context],
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_empty_context_list(client):
    with patch(
        "app.api.learning_context.list_learning_contexts",
        return_value=[],
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert response.json() == []


def test_retrieve_context(client, learning_context):
    with patch(
        "app.api.learning_context.get_learning_context",
        return_value=learning_context,
    ):
        response = client.get(f"{ENDPOINT}/{CONTEXT_ID}")

    assert response.status_code == 200
    assert response.json()["context_id"] == str(CONTEXT_ID)


def test_context_not_accessible(client):
    with patch(
        "app.api.learning_context.get_learning_context",
        return_value=None,
    ):
        response = client.get(f"{ENDPOINT}/{CONTEXT_ID}")

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("POST", "create_learning_context"),
        ("GET", "list_learning_contexts"),
    ],
)
def test_learner_not_accessible(client, method, operation):
    with patch(
        f"app.api.learning_context.{operation}",
        side_effect=LookupError("Learner not found"),
    ):
        response = client.request(
            method,
            ENDPOINT,
            json=VALID_REQUEST if method == "POST" else None,
        )

    assert response.status_code == 404


def test_create_context_for_archived_learner(client):
    with patch(
        "app.api.learning_context.create_learning_context",
        side_effect=ValueError("Learner is not active"),
    ):
        response = client.post(ENDPOINT, json=VALID_REQUEST)

    assert response.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "x" * 121},
        {"context_type": "invalid"},
        {"provider_name": "x" * 201},
        {"description": "x" * 2001},
        {"learner_id": str(uuid4())},
    ],
)
def test_invalid_context_request(client, overrides):
    request = {**VALID_REQUEST, **overrides}

    with patch("app.api.learning_context.create_learning_context") as operation:
        response = client.post(ENDPOINT, json=request)

    assert response.status_code == 422
    operation.assert_not_called()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", ENDPOINT),
        ("GET", ENDPOINT),
        ("GET", f"{ENDPOINT}/{CONTEXT_ID}"),
    ],
)
def test_unauthenticated_request(method, path):
    with TestClient(create_app()) as client:
        response = client.request(
            method,
            path,
            json=VALID_REQUEST if method == "POST" else None,
        )

    assert response.status_code == 401
