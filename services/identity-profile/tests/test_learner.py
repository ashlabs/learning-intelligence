"""Tests for learner creation, retrieval and request validation."""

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
from app.models.learner import Learner, LearnerStatus
from app.schemas.learner import LearnerUpdate

ENDPOINT = "/api/v1/learners"

VALID_REQUEST = {
    "display_name": "Test Learner",
    "timezone": "America/Los_Angeles",
    "preferred_language": "en",
    "role": "parent",
}


@pytest.fixture
def account():
    """Create a synthetic active account."""
    return Account(
        account_id=uuid4(),
        status=AccountStatus.ACTIVE,
    )


@pytest.fixture
def learner():
    """Create a synthetic learner."""
    now = datetime.now(UTC)

    return Learner(
        learner_id=uuid4(),
        display_name="Test Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        status=LearnerStatus.ACTIVE,
        created_at=now,
        updated_at=now,
    )


@pytest.fixture
def client(account):
    """Provide an authorized API test client."""
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: account

    application.dependency_overrides[get_database_session] = lambda: None

    with TestClient(application) as test_client:
        yield test_client


def test_create_learner(client, learner):
    with patch(
        "app.api.learner.create_learner",
        return_value=learner,
    ) as operation:
        response = client.post(ENDPOINT, json=VALID_REQUEST)

    assert response.status_code == 201
    assert response.json()["learner_id"] == str(learner.learner_id)
    operation.assert_called_once()


def test_list_learners(client, learner):
    with patch(
        "app.api.learner.list_learners",
        return_value=[learner],
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_empty_learner_list(client):
    with patch(
        "app.api.learner.list_learners",
        return_value=[],
    ):
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert response.json() == []


def test_retrieve_learner(client, learner):
    with patch(
        "app.api.learner.get_learner",
        return_value=learner,
    ):
        response = client.get(f"{ENDPOINT}/{learner.learner_id}")

    assert response.status_code == 200
    assert response.json()["learner_id"] == str(learner.learner_id)


def test_learner_not_accessible(client):
    with patch(
        "app.api.learner.get_learner",
        return_value=None,
    ):
        response = client.get(f"{ENDPOINT}/{uuid4()}")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "x" * 121},
        {"timezone": "Invalid/Timezone"},
        {"role": "teacher"},
        {"preferred_language": ""},
        {"account_id": str(uuid4())},
    ],
    ids=[
        "empty-name",
        "whitespace-name",
        "long-name",
        "invalid-timezone",
        "invalid-role",
        "invalid-language",
        "client-supplied-account",
    ],
)
def test_invalid_learner_request(client, overrides):
    request = {**VALID_REQUEST, **overrides}

    with patch("app.api.learner.create_learner") as operation:
        response = client.post(ENDPOINT, json=request)

    assert response.status_code == 422
    operation.assert_not_called()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", ENDPOINT),
        ("GET", ENDPOINT),
        ("GET", f"{ENDPOINT}/{uuid4()}"),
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


def test_partial_learner_update():
    request = LearnerUpdate(display_name="Updated Learner")

    assert request.model_dump(exclude_unset=True) == {
        "display_name": "Updated Learner",
    }


@pytest.mark.parametrize("status", ["active", "archived"])
def test_valid_learner_status_update(status):
    request = LearnerUpdate(status=status)

    assert request.status.value == status


@pytest.mark.parametrize(
    "values",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": None},
        {"timezone": None},
        {"timezone": "Invalid/Timezone"},
        {"preferred_language": None},
        {"preferred_language": "x"},
        {"status": None},
        {"status": "deleted"},
        {"learner_id": str(uuid4())},
        {"role": "parent"},
    ],
)
def test_invalid_learner_update(values):
    with pytest.raises(ValidationError):
        LearnerUpdate(**values)


def test_empty_learner_update():
    request = LearnerUpdate()

    assert request.model_dump(exclude_unset=True) == {}
