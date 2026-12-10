"""Tests for service health monitoring endpoints."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_liveness_returns_success() -> None:
    """Verify that the service reports successful liveness."""
    with TestClient(create_app()) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "identity-profile"}


def test_liveness_rejects_post_requests() -> None:
    """Verify that unsupported HTTP methods are rejected."""
    with TestClient(create_app()) as client:
        response = client.post("/health/live")

    assert response.status_code == 405


def test_openapi_includes_liveness_endpoint() -> None:
    """Verify that the liveness endpoint is documented."""
    with TestClient(create_app()) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health/live" in response.json()["paths"]
