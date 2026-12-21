from copy import deepcopy
from unittest.mock import Mock
from uuid import uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.dependencies import get_active_account, get_user_access_token
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.main import create_app
from app.models.assessment_item import AssessmentItem

BASE_URL = "/api/v1/assessment-items"


@pytest.fixture
def authoring_client(monkeypatch, database_session):
    account_id = str(uuid4())
    curriculum_id = str(uuid4())
    objective_id = str(uuid4())
    skill_id = str(uuid4())

    published = {
        "curriculum": {
            "curriculum_id": curriculum_id,
            "draft_revision": 15,
            "status": "approved",
            "subject": "Mathematics",
            "created_by_account_id": account_id,
        },
        "structure": {
            "curriculum_id": curriculum_id,
            "draft_revision": 15,
            "units": [
                {
                    "topics": [
                        {
                            "objectives": [
                                {
                                    "objective_id": objective_id,
                                    "title": "Integer addition",
                                    "description": "Add integers.",
                                    "success_criteria": ["Calculate sums accurately."],
                                    "source_references": [],
                                }
                            ]
                        }
                    ]
                }
            ],
        },
        "skill_mappings": {
            "curriculum_id": curriculum_id,
            "draft_revision": 15,
            "objectives": [
                {
                    "objective_id": objective_id,
                    "resolution_status": "mapped",
                    "mappings": [
                        {
                            "mapping_id": str(uuid4()),
                            "skill_id": skill_id,
                            "skill_code": "MATH-003",
                            "skill_status": "active",
                            "alignment_type": "direct",
                            "review_status": "approved",
                        }
                    ],
                }
            ],
        },
    }

    upstream = Mock(return_value=httpx2.Response(200, json=published))
    monkeypatch.setattr(httpx2, "get", upstream)

    draft = {
        "curriculum_id": curriculum_id,
        "curriculum_revision": 15,
        "objective_id": objective_id,
        "skill_id": skill_id,
        "difficulty": "foundational",
        "candidate": {
            "question_type": "numeric",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "2+3",
            },
            "proposed_answer": {"value": "5"},
        },
    }

    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session
    application.dependency_overrides[get_user_access_token] = lambda: "test-token"
    application.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=account_id,
        status="active",
    )

    with TestClient(application) as client:
        yield client, draft, published, upstream


def create_item(client, draft):
    response = client.post(BASE_URL, json=draft)

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "draft"

    return response.json()["item_id"]


def list_params(draft):
    return {
        "curriculum_id": draft["curriculum_id"],
        "curriculum_revision": draft["curriculum_revision"],
    }


def test_complete_item_lifecycle(authoring_client):
    client, draft, _, _ = authoring_client
    item_id = create_item(client, draft)

    response = client.get(f"{BASE_URL}/{item_id}")
    assert response.status_code == 200
    assert response.json()["origin"] == "instructor_provided"

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.status_code == 200
    assert response.json()["status"] == "validated"
    assert response.json()["question_content"]["prompt"] == "Evaluate: 2+3"

    response = client.get(
        BASE_URL,
        params={**list_params(draft), "status": "validated"},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1

    response = client.put(f"{BASE_URL}/{item_id}", json=draft)
    assert response.status_code == 409

    response = client.post(f"{BASE_URL}/{item_id}/retire")
    assert response.status_code == 200
    assert response.json()["status"] == "retired"

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.status_code == 409


def test_reject_and_correct_item(authoring_client):
    client, draft, _, _ = authoring_client

    incorrect = deepcopy(draft)
    incorrect["candidate"]["proposed_answer"]["value"] = "6"

    item_id = create_item(client, incorrect)

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["verification_metadata"]["reason"] == "invalid_proposed_answer"

    response = client.put(f"{BASE_URL}/{item_id}", json=draft)
    assert response.status_code == 200
    assert response.json()["status"] == "draft"

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.status_code == 200
    assert response.json()["status"] == "validated"


def test_duplicate_item_rejected(authoring_client):
    client, draft, _, _ = authoring_client

    first = create_item(client, draft)
    response = client.post(f"{BASE_URL}/{first}/verify")
    assert response.json()["status"] == "validated"

    duplicate = deepcopy(draft)
    duplicate["candidate"]["problem"]["expression"] = "3+2"

    second = create_item(client, duplicate)
    response = client.post(f"{BASE_URL}/{second}/verify")

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["verification_metadata"]["reason"] == "duplicate_problem"


def test_other_account_cannot_access_item(authoring_client):
    client, draft, _, _ = authoring_client
    item_id = create_item(client, draft)

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    assert client.get(f"{BASE_URL}/{item_id}").status_code == 404
    assert client.put(f"{BASE_URL}/{item_id}", json=draft).status_code == 404
    assert client.post(f"{BASE_URL}/{item_id}/verify").status_code == 404
    assert client.post(f"{BASE_URL}/{item_id}/retire").status_code == 404

    assert client.post(BASE_URL, json=draft).status_code == 403


def test_missing_authentication(authoring_client):
    client, draft, _, _ = authoring_client

    client.app.dependency_overrides.pop(get_user_access_token)
    client.app.dependency_overrides.pop(get_active_account)

    response = client.post(BASE_URL, json=draft)

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("field", "value", "expected_status"),
    [
        ("curriculum_revision", 99, 409),
        ("objective_id", str(uuid4()), 404),
        ("skill_id", str(uuid4()), 422),
    ],
)
def test_invalid_scope(
    authoring_client,
    field,
    value,
    expected_status,
):
    client, draft, _, _ = authoring_client
    draft[field] = value

    response = client.post(BASE_URL, json=draft)

    assert response.status_code == expected_status


def test_unapproved_source(authoring_client):
    client, draft, _, _ = authoring_client

    draft["source_references"] = [
        {
            "source_id": str(uuid4()),
            "segment_id": "unapproved-segment",
        }
    ]

    response = client.post(BASE_URL, json=draft)

    assert response.status_code == 422


def test_archived_curriculum_read_only(authoring_client):
    client, draft, published, upstream = authoring_client
    item_id = create_item(client, draft)

    published["curriculum"]["status"] = "archived"
    upstream.return_value = httpx2.Response(200, json=published)

    assert client.get(f"{BASE_URL}/{item_id}").status_code == 200
    assert client.post(BASE_URL, json=draft).status_code == 409
    assert client.post(f"{BASE_URL}/{item_id}/verify").status_code == 409


def test_curriculum_unavailable(authoring_client, database_session):
    client, draft, _, upstream = authoring_client

    upstream.return_value = httpx2.Response(503)

    response = client.post(BASE_URL, json=draft)

    assert response.status_code == 503

    count = database_session.scalar(
        select(func.count())
        .select_from(AssessmentItem)
        .where(AssessmentItem.curriculum_id == draft["curriculum_id"])
    )

    assert count == 0


def generation_request(draft):
    return {
        "curriculum_id": draft["curriculum_id"],
        "curriculum_revision": draft["curriculum_revision"],
        "objective_id": draft["objective_id"],
        "skill_id": draft["skill_id"],
        "difficulty": draft["difficulty"],
        "question_type": "numeric",
    }


def test_schedule_generation(authoring_client):
    client, draft, _, _ = authoring_client

    response = client.post(
        f"{BASE_URL}/generate",
        json=generation_request(draft),
    )

    assert response.status_code == 202

    job = response.json()

    assert job["status"] == "pending"
    assert job["attempt_count"] == 0
    assert job["result_item_id"] is None
    assert "input_snapshot" not in job
    assert "generation_config" not in job

    response = client.get(f"/api/v1/generation-jobs/{job['job_id']}")

    assert response.status_code == 200
    assert response.json()["job_id"] == job["job_id"]


def test_repeated_generation_request(authoring_client):
    client, draft, _, _ = authoring_client
    payload = generation_request(draft)

    first = client.post(f"{BASE_URL}/generate", json=payload)
    second = client.post(f"{BASE_URL}/generate", json=payload)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["job_id"] == second.json()["job_id"]


def test_generation_job_owner_isolation(authoring_client):
    client, draft, _, _ = authoring_client

    response = client.post(
        f"{BASE_URL}/generate",
        json=generation_request(draft),
    )

    assert response.status_code == 202
    job_id = response.json()["job_id"]

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    response = client.get(f"/api/v1/generation-jobs/{job_id}")

    assert response.status_code == 404


def test_generation_requires_current_revision(authoring_client):
    client, draft, _, _ = authoring_client

    payload = generation_request(draft)
    payload["curriculum_revision"] = 999

    response = client.post(
        f"{BASE_URL}/generate",
        json=payload,
    )

    assert response.status_code == 409


def test_unsupported_generation(authoring_client):
    client, draft, published, upstream = authoring_client

    objective = published["skill_mappings"]["objectives"][0]
    objective["resolution_status"] = "unsupported"
    objective["mappings"] = []

    upstream.return_value = httpx2.Response(
        200,
        json=published,
    )

    payload = generation_request(draft)
    payload["skill_id"] = None

    response = client.post(
        f"{BASE_URL}/generate",
        json=payload,
    )

    assert response.status_code == 422


def test_generation_dependency_failure(authoring_client):
    client, draft, _, upstream = authoring_client

    upstream.return_value = httpx2.Response(503)

    response = client.post(
        f"{BASE_URL}/generate",
        json=generation_request(draft),
    )

    assert response.status_code == 503
