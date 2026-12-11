"""HTTP API integration tests for curriculum management."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.main import create_app
from scripts.seed_canonical_skills import seed_canonical_skills

BASE_URL = "/api/v1/curricula"
SKILLS_URL = "/api/v1/canonical-skills"


@pytest.fixture
def application(database_session):
    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    yield application

    application.dependency_overrides.clear()


@pytest.fixture
def client(application):
    return TestClient(application)


@pytest.fixture
def account(application):
    account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: account

    return account


@pytest.fixture
def curriculum(client, account):
    response = client.post(
        BASE_URL,
        json={
            "title": "Grade 7 Mathematics",
            "subject": "Mathematics",
        },
    )

    assert response.status_code == 201
    return response.json()


def test_create_curriculum(curriculum, account):
    assert curriculum["status"] == "draft"
    assert curriculum["draft_revision"] == 0
    assert curriculum["created_by_account_id"] == str(account.account_id)


def test_retrieve_curriculum(client, curriculum):
    response = client.get(f"{BASE_URL}/{curriculum['curriculum_id']}")

    assert response.status_code == 200
    assert response.json() == curriculum


def test_list_curricula(client, curriculum):
    response = client.get(BASE_URL)

    assert response.status_code == 200
    assert response.json()["total"] == 1


def test_update_curriculum(client, curriculum):
    response = client.patch(
        f"{BASE_URL}/{curriculum['curriculum_id']}",
        json={
            "expected_revision": 0,
            "title": "Updated Mathematics",
        },
    )

    assert response.status_code == 200
    assert response.json()["draft_revision"] == 1
    assert response.json()["title"] == "Updated Mathematics"


def test_stale_revision(client, curriculum):
    response = client.patch(
        f"{BASE_URL}/{curriculum['curriculum_id']}",
        json={
            "expected_revision": 99,
            "title": "Stale update",
        },
    )

    assert response.status_code == 409


def test_delete_curriculum(client, curriculum):
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.delete(
        url,
        params={"expected_revision": 0},
    )

    assert response.status_code == 204
    assert client.get(url).status_code == 404


def test_unknown_curriculum(client, account):
    response = client.get(f"{BASE_URL}/{uuid4()}")

    assert response.status_code == 404


def test_unauthorized_curriculum_access(client, application, curriculum):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    response = client.get(f"{BASE_URL}/{curriculum['curriculum_id']}")

    assert response.status_code == 404


def test_missing_authentication(client):
    response = client.get(BASE_URL)

    assert response.status_code == 401


def test_invalid_creation_request(client, account):
    response = client.post(
        BASE_URL,
        json={"title": ""},
    )

    assert response.status_code == 422


def test_invalid_pagination(client, account):
    response = client.get(
        BASE_URL,
        params={"limit": 101},
    )

    assert response.status_code == 422


def test_list_canonical_skills(client, account, database_session):
    seed_canonical_skills(database_session)

    response = client.get(SKILLS_URL)

    assert response.status_code == 200
    assert len(response.json()) == 8


def test_filter_canonical_skills(client, account, database_session):
    seed_canonical_skills(database_session)

    response = client.get(
        SKILLS_URL,
        params={"status": "retired"},
    )

    assert response.status_code == 200
    assert response.json() == []


def test_unknown_canonical_skill(client, account):
    response = client.get(f"{SKILLS_URL}/{uuid4()}")

    assert response.status_code == 404


def test_canonical_skills_require_authentication(client):
    response = client.get(SKILLS_URL)

    assert response.status_code == 401
