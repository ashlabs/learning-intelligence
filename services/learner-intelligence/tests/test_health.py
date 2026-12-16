from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.dependencies import get_database_session
from app.main import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LEARNER_INTELLIGENCE_DB_APP_PASSWORD", "test-password")

    application = create_app()
    session = Mock(spec=Session)
    application.dependency_overrides[get_database_session] = lambda: session

    with TestClient(application) as test_client:
        yield test_client, session


def test_liveness(client):
    http, session = client

    response = http.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "learner-intelligence",
    }
    session.execute.assert_not_called()


def test_readiness_success(client):
    http, session = client

    response = http.get("/health/ready")

    assert response.status_code == 200
    session.execute.assert_called_once()


def test_readiness_database_unavailable(client):
    http, session = client
    session.execute.side_effect = SQLAlchemyError()

    response = http.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_liveness_rejects_post(client):
    http, _ = client

    assert http.post("/health/live").status_code == 405
