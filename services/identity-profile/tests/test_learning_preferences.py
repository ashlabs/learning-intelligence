"""Tests for learning preference REST APIs."""

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learning_preferences import LearningPreferences

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()

LEARNER_URL = f"/api/v1/learners/{LEARNER_ID}/preferences"
CONTEXT_URL = f"/api/v1/learners/{LEARNER_ID}/contexts/{CONTEXT_ID}/preferences"

VALID_REQUEST = {
    "preferred_session_duration": 30,
    "preferred_sessions_per_week": 5,
}

SERVICE_MODULE = "app.api.learning_preferences"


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


@pytest.fixture
def preferences():
    """Create a synthetic preference record."""
    now = datetime.now(UTC)

    return LearningPreferences(
        preference_id=uuid4(),
        learner_id=LEARNER_ID,
        preferred_session_duration=30,
        preferred_sessions_per_week=5,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.parametrize("url", [LEARNER_URL, CONTEXT_URL])
def test_retrieve_preferences(client, preferences, url):
    with patch(
        f"{SERVICE_MODULE}.get_preferences",
        return_value=preferences,
    ):
        response = client.get(url)

    assert response.status_code == 200
    assert response.json()["preferred_session_duration"] == 30


def test_explicit_preferences_not_found(client):
    with patch(
        f"{SERVICE_MODULE}.get_preferences",
        return_value=None,
    ):
        response = client.get(LEARNER_URL)

    assert response.status_code == 404


@pytest.mark.parametrize("url", [LEARNER_URL, CONTEXT_URL])
def test_resolved_preferences(client, url):
    result = {
        "values": {
            "preferred_session_duration": 30,
        },
        "sources": {
            "preferred_session_duration": ["learner"],
        },
    }

    with patch(
        f"{SERVICE_MODULE}.get_resolved_preferences",
        return_value=result,
    ):
        response = client.get(f"{url}?resolved=true")

    assert response.status_code == 200
    assert response.json()["values"]["preferred_session_duration"] == 30
    assert response.json()["sources"]["preferred_session_duration"] == ["learner"]


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("PUT", "replace_preferences"),
        ("PATCH", "patch_preferences"),
    ],
)
@pytest.mark.parametrize("url", [LEARNER_URL, CONTEXT_URL])
def test_write_preferences(client, preferences, method, operation, url):
    with patch(
        f"{SERVICE_MODULE}.{operation}",
        return_value=preferences,
    ) as service:
        response = client.request(method, url, json=VALID_REQUEST)

    assert response.status_code == 200
    service.assert_called_once()


@pytest.mark.parametrize("url", [LEARNER_URL, CONTEXT_URL])
def test_delete_preferences(client, url):
    with patch(f"{SERVICE_MODULE}.delete_preferences") as service:
        response = client.delete(url)

    assert response.status_code == 204
    assert response.content == b""
    service.assert_called_once()


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("GET", "get_preferences"),
        ("PUT", "replace_preferences"),
        ("PATCH", "patch_preferences"),
        ("DELETE", "delete_preferences"),
    ],
)
def test_inaccessible_learner(client, method, operation):
    with patch(
        f"{SERVICE_MODULE}.{operation}",
        side_effect=LookupError("Learner not found"),
    ):
        response = client.request(method, CONTEXT_URL, json=VALID_REQUEST)

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("PUT", "replace_preferences"),
        ("PATCH", "patch_preferences"),
        ("DELETE", "delete_preferences"),
    ],
)
def test_insufficient_write_permission(client, method, operation):
    with patch(
        f"{SERVICE_MODULE}.{operation}",
        side_effect=PermissionError("Preference access denied"),
    ):
        response = client.request(method, CONTEXT_URL, json=VALID_REQUEST)

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("PUT", "replace_preferences"),
        ("PATCH", "patch_preferences"),
    ],
)
def test_invalid_availability_override(client, method, operation):
    with patch(
        f"{SERVICE_MODULE}.{operation}",
        side_effect=ValueError("Availability exceeds inherited availability"),
    ):
        response = client.request(method, CONTEXT_URL, json=VALID_REQUEST)

    assert response.status_code == 409


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE"])
def test_invalid_route_scope(client, method):
    response = client.request(
        method,
        f"{LEARNER_URL}?context_id={CONTEXT_ID}",
        json=VALID_REQUEST,
    )

    assert response.status_code == 400


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE"])
def test_unauthenticated_preferences(method):
    with TestClient(create_app()) as client:
        response = client.request(method, LEARNER_URL, json=VALID_REQUEST)

    assert response.status_code == 401


@pytest.mark.parametrize("method", ["PUT", "PATCH"])
def test_invalid_request(client, method):
    response = client.request(
        method,
        LEARNER_URL,
        json={"preferred_session_duration": -1},
    )

    assert response.status_code == 422
