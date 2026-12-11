"""Tests for learning context updates and lifecycle operations."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learning_context import (
    LearningContext,
    LearningContextStatus,
    LearningContextType,
)
from app.schemas.learning_context import LearningContextUpdate

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()

ENDPOINT = f"/api/v1/learners/{LEARNER_ID}/contexts/{CONTEXT_ID}"

SERVICE = "app.api.learning_context.update_learning_context"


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


def create_context_record(status):
    """Construct a synthetic learning context."""
    now = datetime.now(UTC)

    return LearningContext(
        context_id=CONTEXT_ID,
        learner_id=LEARNER_ID,
        display_name="Updated Mathematics",
        context_type=LearningContextType.SCHOOL,
        provider_name="Test School",
        description=None,
        status=status,
        created_at=now,
        updated_at=now,
    )


def test_partial_context_update():
    request = LearningContextUpdate(display_name="Updated Mathematics")

    assert request.model_dump(exclude_unset=True) == {
        "display_name": "Updated Mathematics",
    }


def test_clear_optional_context_attributes():
    request = LearningContextUpdate(
        provider_name=None,
        description=None,
    )

    assert request.model_dump(exclude_unset=True) == {
        "provider_name": None,
        "description": None,
    }


def test_empty_context_update():
    request = LearningContextUpdate()

    assert request.model_dump(exclude_unset=True) == {}


@pytest.mark.parametrize(
    "values",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": None},
        {"display_name": "x" * 121},
        {"context_type": None},
        {"context_type": "invalid"},
        {"provider_name": ""},
        {"provider_name": "x" * 201},
        {"description": "x" * 2001},
        {"status": None},
        {"status": "deleted"},
        {"learner_id": str(uuid4())},
        {"context_id": str(uuid4())},
    ],
)
def test_invalid_context_update(values):
    with pytest.raises(ValidationError):
        LearningContextUpdate(**values)


def test_update_context_profile(client):
    with patch(
        SERVICE,
        return_value=create_context_record(LearningContextStatus.ACTIVE),
    ):
        response = client.patch(
            ENDPOINT,
            json={"display_name": "Updated Mathematics"},
        )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Updated Mathematics"


@pytest.mark.parametrize("status", ["archived", "active"])
def test_context_lifecycle_transition(client, status):
    with patch(
        SERVICE,
        return_value=create_context_record(LearningContextStatus(status)),
    ) as operation:
        response = client.patch(
            ENDPOINT,
            json={"status": status},
        )

    assert response.status_code == 200
    assert response.json()["status"] == status
    operation.assert_called_once()


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (LookupError("Learner not found"), 404),
        (LookupError("Learning context not found"), 404),
        (ValueError("Learner is not active"), 409),
        (ValueError("Learning context is not active"), 409),
    ],
)
def test_context_update_errors(client, error, expected_status):
    with patch(SERVICE, side_effect=error):
        response = client.patch(
            ENDPOINT,
            json={"status": "archived"},
        )

    assert response.status_code == expected_status


def test_unauthenticated_context_update():
    with TestClient(create_app()) as client:
        response = client.patch(
            ENDPOINT,
            json={"status": "archived"},
        )

    assert response.status_code == 401
