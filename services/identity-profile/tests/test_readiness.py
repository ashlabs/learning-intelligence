"""Tests for database readiness monitoring."""

from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.database.dependencies import get_database_session
from app.main import create_app


def test_readiness_with_available_database() -> None:
    """Verify readiness when database connectivity succeeds."""
    application = create_app()
    session = MagicMock()

    application.dependency_overrides[get_database_session] = lambda: session

    with TestClient(application) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "identity-profile"}
    session.execute.assert_called_once()


def test_readiness_with_unavailable_database() -> None:
    """Verify readiness failure without affecting liveness."""
    application = create_app()
    session = MagicMock()

    session.execute.side_effect = OperationalError(
        None, None, Exception("Database connection failed")
    )

    application.dependency_overrides[get_database_session] = lambda: session

    with TestClient(application) as client:
        readiness_response = client.get("/health/ready")
        liveness_response = client.get("/health/live")

    assert readiness_response.status_code == 503
    assert readiness_response.json() == {"detail": "Database unavailable"}
    assert liveness_response.status_code == 200
