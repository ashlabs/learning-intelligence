from uuid import uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.main import create_app


@pytest.fixture
def authorized_account_client():
    application = create_app()

    application.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    def unexpected_database_access():
        pytest.fail("Unauthorized request accessed the database")

    application.dependency_overrides[get_database_session] = unexpected_database_access

    return TestClient(application)


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [
        (401, 401),
        (403, 403),
        (404, 404),
        (500, 503),
        (503, 503),
    ],
)
def test_learner_access_denied(
    monkeypatch,
    authorized_account_client,
    upstream_status,
    expected_status,
):
    monkeypatch.setattr(
        httpx2,
        "get",
        lambda *args, **kwargs: httpx2.Response(upstream_status),
    )

    response = authorized_account_client.get(
        f"/api/v1/learners/{uuid4()}/skills",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == expected_status


def test_learner_identity_mismatch(monkeypatch, authorized_account_client):
    monkeypatch.setattr(
        httpx2,
        "get",
        lambda *args, **kwargs: httpx2.Response(
            200,
            json={
                "learner_id": str(uuid4()),
                "status": "active",
            },
        ),
    )

    response = authorized_account_client.get(
        f"/api/v1/learners/{uuid4()}/skills",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 503


def test_missing_access_token(authorized_account_client):
    response = authorized_account_client.get(f"/api/v1/learners/{uuid4()}/skills")

    assert response.status_code == 401
