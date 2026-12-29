from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.dependencies import get_active_account, get_user_access_token
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.integrations.learner_intelligence import (
    EvidenceSubmissionError,
    LearningInteractionResponse,
)
from app.main import create_app
from app.models.assessment_answer_access import AssessmentAnswerAccess
from app.models.assessment_attempt import AssessmentAttempt
from app.models.assessment_item import AssessmentItem, ItemOrigin, ItemStatus
from app.models.assessment_presentation import AssessmentPresentation
from app.models.assistance_event import AssistanceEvent
from app.models.outbox_event import OutboxEvent
from app.schemas.assessment_item import AssessmentItemDraft
from app.schemas.deletion_event import DeletionRequestEvent
from app.services import assessment_evidence
from app.services.data_deletion import process_deletion_request
from app.services.item_admission import (
    ResolvedAssessmentScope,
    create_item_draft,
    verify_item_draft,
)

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


@pytest.fixture
def presentation_client(authoring_client, monkeypatch):
    client, draft, published, upstream = authoring_client

    evidence_upstream = Mock(
        side_effect=EvidenceSubmissionError(
            "learner_intelligence_unavailable",
            retryable=True,
        ),
    )

    monkeypatch.setattr(
        assessment_evidence,
        "submit_learning_interaction",
        evidence_upstream,
    )

    item_id = create_item(client, draft)

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.json()["status"] == "validated"

    learner_id = str(uuid4())
    context_id = str(uuid4())
    association_id = str(uuid4())

    learner = {
        "learner_id": learner_id,
        "status": "active",
    }

    context = {
        "context_id": context_id,
        "learner_id": learner_id,
        "status": "active",
    }

    association = {
        "curriculum_association_id": association_id,
        "curriculum_id": draft["curriculum_id"],
        "learning_context_id": context_id,
        "status": "active",
    }

    learner_path = f"/api/v1/learners/{learner_id}"
    context_path = f"{learner_path}/contexts/{context_id}"
    association_path = f"{context_path}/curriculum-associations/{association_id}"

    responses = {
        f"{learner_path}/access": [
            {
                "account_id": published["curriculum"]["created_by_account_id"],
                "learner_id": learner_id,
                "role": "student",
                "status": "active",
            },
        ],
        learner_path: learner,
        context_path: context,
        f"{association_path}/published": {
            "learner_id": learner_id,
            "association": association,
            "published": published,
        },
        f"/api/v1/curricula/{draft['curriculum_id']}/published": published,
    }

    def retrieve(url, **_kwargs):
        for path, data in responses.items():
            if url.endswith(path):
                return httpx2.Response(200, json=data)

        return httpx2.Response(404)

    upstream.side_effect = retrieve

    return {
        "client": client,
        "evidence_upstream": evidence_upstream,
        "path": f"{association_path}/assessment-presentations",
        "item_id": item_id,
        "draft": draft,
        "learner": learner,
        "context": context,
        "association": association,
        "published": published,
        "responses": responses,
        "payload": {
            "curriculum_revision": draft["curriculum_revision"],
            "objective_id": draft["objective_id"],
            "skill_id": draft["skill_id"],
            "difficulty": draft["difficulty"],
        },
    }


def test_presentation_delivery(presentation_client):
    data = presentation_client

    response = data["client"].post(
        data["path"],
        json=data["payload"],
    )

    assert response.status_code == 201, response.text

    presentation = response.json()

    assert presentation["item_id"] == data["item_id"]
    assert presentation["status"] == "active"
    assert presentation["question_content"]["prompt"] == "Evaluate: 2+3"

    assert (
        not {
            "answer_specification",
            "verification_specification",
            "verification_metadata",
            "generation_metadata",
            "requested_by_account_id",
        }
        & presentation.keys()
    )

    response = data["client"].get(f"{data['path']}/{presentation['presentation_id']}")

    assert response.status_code == 200
    assert response.json() == presentation


def test_presentation_repetition_policy(presentation_client):
    data = presentation_client
    client = data["client"]

    first = client.post(data["path"], json=data["payload"])
    assert first.status_code == 201

    second = client.post(data["path"], json=data["payload"])
    assert second.status_code == 409

    repeated = client.post(
        data["path"],
        json={**data["payload"], "allow_repeat": True},
    )

    assert repeated.status_code == 201
    assert repeated.json()["item_id"] == first.json()["item_id"]
    assert repeated.json()["presentation_id"] != first.json()["presentation_id"]


def test_presentation_requires_matching_difficulty(presentation_client):
    data = presentation_client

    response = data["client"].post(
        data["path"],
        json={**data["payload"], "difficulty": "advanced"},
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "resource",
    ["learner", "context", "association"],
)
def test_presentation_requires_active_scope(presentation_client, resource):
    data = presentation_client
    data[resource]["status"] = "archived"

    response = data["client"].post(
        data["path"],
        json=data["payload"],
    )

    assert response.status_code == 409


def test_presentation_revision_mismatch(presentation_client):
    data = presentation_client

    response = data["client"].post(
        data["path"],
        json={**data["payload"], "curriculum_revision": 99},
    )

    assert response.status_code == 409


def test_inconsistent_presentation_association(presentation_client):
    data = presentation_client

    data["association"]["learning_context_id"] = str(uuid4())

    response = data["client"].post(
        data["path"],
        json=data["payload"],
    )

    assert response.status_code == 503


def test_presentation_other_account_denied(presentation_client):
    data = presentation_client
    client = data["client"]

    response = client.post(data["path"], json=data["payload"])
    assert response.status_code == 201

    presentation_id = response.json()["presentation_id"]

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    assert client.get(f"{data['path']}/{presentation_id}").status_code == 404


def test_retired_item_not_presented(presentation_client):
    data = presentation_client
    client = data["client"]

    response = client.post(f"{BASE_URL}/{data['item_id']}/retire")

    assert response.status_code == 200

    response = client.post(data["path"], json=data["payload"])

    assert response.status_code == 409


def test_presentation_prefers_unseen_question(presentation_client):
    data = presentation_client
    client = data["client"]

    first = client.post(data["path"], json=data["payload"])
    assert first.status_code == 201

    draft = deepcopy(data["draft"])
    draft["candidate"]["problem"]["expression"] = "2+4"
    draft["candidate"]["proposed_answer"]["value"] = "6"

    item_id = create_item(client, draft)

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.json()["status"] == "validated"

    second = client.post(
        data["path"],
        json={**data["payload"], "allow_repeat": True},
    )

    assert second.status_code == 201
    assert second.json()["item_id"] == item_id


def test_cross_curriculum_duplicate_excluded(presentation_client):
    data = presentation_client
    client = data["client"]

    first = client.post(data["path"], json=data["payload"])
    assert first.status_code == 201

    curriculum_id = str(uuid4())
    objective_id = str(uuid4())
    association_id = str(uuid4())

    published = deepcopy(data["published"])
    published["curriculum"]["curriculum_id"] = curriculum_id
    published["structure"]["curriculum_id"] = curriculum_id
    published["skill_mappings"]["curriculum_id"] = curriculum_id

    published["structure"]["units"][0]["topics"][0]["objectives"][0]["objective_id"] = objective_id

    published["skill_mappings"]["objectives"][0]["objective_id"] = objective_id

    draft = deepcopy(data["draft"])
    draft["curriculum_id"] = curriculum_id
    draft["objective_id"] = objective_id

    data["responses"][f"/api/v1/curricula/{curriculum_id}/published"] = published

    item_id = create_item(client, draft)

    response = client.post(f"{BASE_URL}/{item_id}/verify")
    assert response.json()["status"] == "validated"

    association = {
        **data["association"],
        "curriculum_id": curriculum_id,
        "curriculum_association_id": association_id,
    }

    path = data["path"].removesuffix("/assessment-presentations")
    path = f"{path.rsplit('/', 1)[0]}/{association_id}"

    data["responses"][f"{path}/published"] = {
        "learner_id": data["learner"]["learner_id"],
        "association": association,
        "published": published,
    }

    response = client.post(
        f"{path}/assessment-presentations",
        json={**data["payload"], "objective_id": objective_id},
    )

    assert response.status_code == 409


def attempt_path(data):
    response = data["client"].post(
        data["path"],
        json=data["payload"],
    )

    assert response.status_code == 201

    return f"{data['path']}/{response.json()['presentation_id']}/attempts"


def attempt_request(value):
    return {
        "assessment_attempt_id": str(uuid4()),
        "answer": {"value": value},
    }


def test_correct_attempt_and_idempotency(presentation_client):
    data = presentation_client
    client = data["client"]
    path = attempt_path(data)

    payload = attempt_request("5")

    first = client.post(path, json=payload)

    assert first.status_code == 200, first.text
    assert first.json()["grading_status"] == "verified"
    assert first.json()["is_correct"] is True
    assert first.json()["evidence_status"] == "pending"
    assert first.json()["assistance_status"] == "unknown"

    replay = client.post(path, json=payload)

    assert replay.status_code == 200
    assert replay.json() == first.json()

    conflicting = client.post(
        path,
        json={**payload, "answer": {"value": "6"}},
    )

    assert conflicting.status_code == 409

    presentation = client.get(path.removesuffix("/attempts"))

    assert presentation.json()["status"] == "completed"

    assert client.post(path, json=attempt_request("5")).status_code == 409


def test_incorrect_then_correct_attempt(presentation_client):
    data = presentation_client
    client = data["client"]
    path = attempt_path(data)

    first = client.post(path, json=attempt_request("6"))

    assert first.status_code == 200
    assert first.json()["grading_status"] == "verified"
    assert first.json()["is_correct"] is False
    assert first.json()["evidence_status"] == "pending"

    presentation = client.get(path.removesuffix("/attempts"))

    assert presentation.json()["status"] == "active"

    second = client.post(path, json=attempt_request("5"))

    assert second.status_code == 200
    assert second.json()["is_correct"] is True
    assert second.json()["assessment_attempt_id"] != first.json()["assessment_attempt_id"]


def test_practice_history(presentation_client):
    data = presentation_client
    client = data["client"]

    empty = client.get(data["path"])
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"entries": [], "has_more": False}

    path = attempt_path(data)
    wrong = client.post(path, json=attempt_request("6"))
    assert wrong.status_code == 200, wrong.text

    active = client.get(data["path"])
    assert active.status_code == 200, active.text
    entry = active.json()["entries"][0]
    assert entry["is_correct"] is False
    assert entry["submitted_answer"]["value"] == "6"
    assert entry["question_content"]["prompt"] == "Evaluate: 2+3"
    assert entry["solution_steps"] == []
    assert entry["presentation_status"] == "active"

    correct = client.post(path, json=attempt_request("5"))
    assert correct.status_code == 200, correct.text
    evidence_calls = data["evidence_upstream"].call_count

    first = client.get(data["path"], params={"limit": 1})
    assert first.status_code == 200, first.text
    assert first.json()["has_more"] is True
    entry = first.json()["entries"][0]
    assert entry["is_correct"] is True
    assert entry["solution_steps"][-1] == "Answer: 5"
    assert "answer_specification" not in entry

    second = client.get(data["path"], params={"limit": 1, "offset": 1})
    assert second.status_code == 200, second.text
    assert second.json()["has_more"] is False
    entry = second.json()["entries"][0]
    assert entry["assessment_attempt_id"] == wrong.json()["assessment_attempt_id"]
    assert entry["solution_steps"]
    assert data["evidence_upstream"].call_count == evidence_calls


def test_practice_history_account_isolation(presentation_client):
    data = presentation_client
    client = data["client"]
    assert client.post(attempt_path(data), json=attempt_request("5")).status_code == 200

    other_account = str(uuid4())
    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=other_account,
        status="active",
    )
    assert client.get(data["path"]).status_code == 403

    access_path = f"/api/v1/learners/{data['learner']['learner_id']}/access"
    data["responses"][access_path].append(
        {
            "account_id": other_account,
            "learner_id": data["learner"]["learner_id"],
            "role": "student",
            "status": "active",
        }
    )
    response = client.get(data["path"])
    assert response.status_code == 200, response.text
    assert response.json() == {"entries": [], "has_more": False}


def test_malformed_answer_not_evidence(presentation_client):
    data = presentation_client
    path = attempt_path(data)

    response = data["client"].post(
        path,
        json=attempt_request("abc"),
    )

    assert response.status_code == 200
    assert response.json()["grading_status"] == "invalid"
    assert response.json()["is_correct"] is None
    assert response.json()["evidence_status"] == "not_eligible"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("is_correct", True),
        ("grading_status", "verified"),
        ("assistance_status", "independent"),
    ],
)
def test_client_cannot_supply_grading(
    presentation_client,
    field,
    value,
):
    data = presentation_client
    path = attempt_path(data)

    response = data["client"].post(
        path,
        json={**attempt_request("5"), field: value},
    )

    assert response.status_code == 422


def test_other_account_cannot_submit_attempt(presentation_client):
    data = presentation_client
    client = data["client"]
    path = attempt_path(data)

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    assert (
        client.post(
            path,
            json=attempt_request("5"),
        ).status_code
        == 404
    )


def test_progressive_assistance_delivery(presentation_client):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data).removesuffix("/attempts") + "/assistance"

    stages = [
        "guiding_question",
        "conceptual_hint",
        "procedural_hint",
        "worked_explanation",
    ]

    for sequence, stage in enumerate(stages, start=1):
        payload = {"assistance_id": str(uuid4())}

        response = client.post(path, json=payload)

        assert response.status_code == 200, response.text

        event = response.json()

        assert event["sequence_number"] == sequence
        assert event["assistance_type"] == stage
        assert event["content"]["reveals_solution"] is (sequence == 4)

        replay = client.post(path, json=payload)

        assert replay.json() == event

    history = client.get(path)

    assert history.status_code == 200
    assert len(history.json()) == 4

    assert (
        client.post(
            path,
            json={"assistance_id": str(uuid4())},
        ).status_code
        == 409
    )


def test_assistance_changes_subsequent_attempts(presentation_client):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data)
    assistance_path = path.removesuffix("/attempts") + "/assistance"

    first_payload = attempt_request("6")

    first = client.post(path, json=first_payload)

    assert first.json()["assistance_status"] == "unknown"

    hint_payload = {"assistance_id": str(uuid4())}

    hint = client.post(assistance_path, json=hint_payload)

    assert hint.status_code == 200

    second = client.post(path, json=attempt_request("5"))

    assert second.json()["is_correct"] is True
    assert second.json()["assistance_status"] == "assisted"

    replay = client.post(path, json=first_payload)

    assert replay.json() == first.json()

    assert (
        client.post(
            assistance_path,
            json=hint_payload,
        ).json()
        == hint.json()
    )

    assert (
        client.post(
            assistance_path,
            json={"assistance_id": str(uuid4())},
        ).status_code
        == 409
    )


def test_assistance_exposure_across_presentations(presentation_client):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data).removesuffix("/attempts")

    hint = client.post(
        f"{path}/assistance",
        json={"assistance_id": str(uuid4())},
    )

    assert hint.status_code == 200

    repeated = client.post(
        data["path"],
        json={**data["payload"], "allow_repeat": True},
    )

    assert repeated.status_code == 201

    presentation_id = repeated.json()["presentation_id"]

    result = client.post(
        f"{data['path']}/{presentation_id}/attempts",
        json=attempt_request("5"),
    )

    assert result.status_code == 200
    assert result.json()["assistance_status"] == "assisted"


def test_client_cannot_skip_assistance_stages(presentation_client):
    data = presentation_client
    path = attempt_path(data).removesuffix("/attempts")

    response = data["client"].post(
        f"{path}/assistance",
        json={
            "assistance_id": str(uuid4()),
            "assistance_type": "worked_explanation",
        },
    )

    assert response.status_code == 422


def test_other_account_cannot_request_assistance(presentation_client):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data).removesuffix("/attempts")

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    assert (
        client.post(
            f"{path}/assistance",
            json={"assistance_id": str(uuid4())},
        ).status_code
        == 404
    )


def create_unexposed_ai_item(data, database_session):
    draft = deepcopy(data["draft"])

    draft["difficulty"] = "standard"
    draft["candidate"]["problem"]["expression"] = "-8+3"
    draft["candidate"]["proposed_answer"]["value"] = "-5"

    scope = ResolvedAssessmentScope(
        curriculum_id=UUID(draft["curriculum_id"]),
        curriculum_revision=draft["curriculum_revision"],
        objective_id=UUID(draft["objective_id"]),
        curriculum_status="approved",
        subject="Mathematics",
        skill_id=UUID(draft["skill_id"]),
        alignment_type="direct",
        classification_skill_code="MATH-003",
    )

    account_id = UUID(data["published"]["curriculum"]["created_by_account_id"])

    item = create_item_draft(
        database_session,
        AssessmentItemDraft.model_validate(draft),
        scope,
        origin=ItemOrigin.AI_GENERATED,
        account_id=account_id,
    )

    item = verify_item_draft(database_session, item.item_id, scope)

    assert item.status == ItemStatus.VALIDATED

    return item, account_id


def submit_ai_attempt(data):
    response = data["client"].post(
        data["path"],
        json={**data["payload"], "difficulty": "standard"},
    )

    assert response.status_code == 201, response.text

    presentation_id = response.json()["presentation_id"]

    result = data["client"].post(
        f"{data['path']}/{presentation_id}/attempts",
        json=attempt_request("-5"),
    )

    assert result.status_code == 200, result.text

    return result.json()


def test_unexposed_ai_answer_is_independent(
    presentation_client,
    database_session,
):
    data = presentation_client

    item, account_id = create_unexposed_ai_item(data, database_session)

    result = submit_ai_attempt(data)

    assert result["is_correct"] is True
    assert result["assistance_status"] == "independent"

    access = database_session.get(
        AssessmentAnswerAccess,
        (item.item_id, account_id),
        populate_existing=True,
    )

    assert access.exposed_at is not None


def test_author_read_prevents_independence(
    presentation_client,
    database_session,
):
    data = presentation_client

    item, _ = create_unexposed_ai_item(data, database_session)

    response = data["client"].get(f"{BASE_URL}/{item.item_id}")

    assert response.status_code == 200

    result = submit_ai_attempt(data)

    assert result["assistance_status"] == "unknown"


def test_question_bank_list_prevents_independence(
    presentation_client,
    database_session,
):
    data = presentation_client

    create_unexposed_ai_item(data, database_session)

    response = data["client"].get(
        BASE_URL,
        params=list_params(data["draft"]),
    )

    assert response.status_code == 200

    result = submit_ai_attempt(data)

    assert result["assistance_status"] == "unknown"


def test_missing_exposure_record_is_unknown(
    presentation_client,
    database_session,
):
    data = presentation_client

    item, account_id = create_unexposed_ai_item(data, database_session)

    access = database_session.get(
        AssessmentAnswerAccess,
        (item.item_id, account_id),
    )

    database_session.delete(access)
    database_session.flush()

    result = submit_ai_attempt(data)

    assert result["assistance_status"] == "unknown"


def acknowledge_evidence(request, *_args):
    return LearningInteractionResponse(
        interaction_id=uuid4(),
        assessment_attempt_id=request.assessment_attempt_id,
        recorded_at=datetime.now(UTC),
        attributed_skill_count=len(request.skill_outcomes),
    )


@pytest.mark.parametrize(
    ("answer", "correct"),
    [("5", True), ("6", False)],
)
def test_verified_evidence_delivery(
    presentation_client,
    database_session,
    answer,
    correct,
):
    data = presentation_client
    client = data["client"]
    upstream = data["evidence_upstream"]

    upstream.side_effect = acknowledge_evidence

    path = attempt_path(data)
    payload = attempt_request(answer)

    response = client.post(path, json=payload)

    assert response.status_code == 200
    assert response.json()["evidence_status"] == "submitted"
    assert response.json()["is_correct"] is correct
    assert response.json()["interaction_id"] is not None
    assert response.json()["evidence_error_code"] is None

    submitted = upstream.call_args.args[0]

    assert submitted.is_correct is correct
    assert submitted.assessment_attempt_id == UUID(payload["assessment_attempt_id"])
    assert len(submitted.skill_outcomes) == 1

    stored = database_session.get(
        AssessmentAttempt,
        submitted.assessment_attempt_id,
        populate_existing=True,
    )

    assert stored.evidence_status == "submitted"

    replay = client.post(path, json=payload)

    assert replay.json() == response.json()
    upstream.assert_called_once()


def test_evidence_retry_after_outage(presentation_client):
    data = presentation_client
    client = data["client"]
    upstream = data["evidence_upstream"]

    path = attempt_path(data)
    payload = attempt_request("5")

    first = client.post(path, json=payload)

    assert first.status_code == 200
    assert first.json()["evidence_status"] == "pending"
    assert first.json()["evidence_error_code"] == "learner_intelligence_unavailable"

    original = upstream.call_args.args[0]

    upstream.side_effect = acknowledge_evidence

    retry_path = f"{path}/{payload['assessment_attempt_id']}/evidence"

    recovered = client.post(retry_path)

    assert recovered.status_code == 200
    assert recovered.json()["evidence_status"] == "submitted"
    assert recovered.json()["evidence_error_code"] is None
    assert upstream.call_args.args[0] == original

    replay = client.post(retry_path)

    assert replay.json() == recovered.json()
    assert upstream.call_count == 2


def test_invalid_response_not_submitted(presentation_client):
    data = presentation_client
    path = attempt_path(data)

    response = data["client"].post(
        path,
        json=attempt_request("abc"),
    )

    assert response.status_code == 200
    assert response.json()["evidence_status"] == "not_eligible"

    data["evidence_upstream"].assert_not_called()


def test_evidence_conflict_blocks_retry(presentation_client):
    data = presentation_client
    client = data["client"]
    upstream = data["evidence_upstream"]

    upstream.side_effect = EvidenceSubmissionError(
        "evidence_conflict",
        retryable=False,
    )

    path = attempt_path(data)
    payload = attempt_request("5")

    first = client.post(path, json=payload)

    assert first.status_code == 200
    assert first.json()["evidence_status"] == "pending"
    assert first.json()["evidence_error_code"] == "evidence_conflict"

    retry = client.post(f"{path}/{payload['assessment_attempt_id']}/evidence")

    assert retry.json() == first.json()
    upstream.assert_called_once()


def test_unauthorized_evidence_retry(presentation_client):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data)
    payload = attempt_request("5")

    assert client.post(path, json=payload).status_code == 200

    client.app.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    response = client.post(f"{path}/{payload['assessment_attempt_id']}/evidence")

    assert response.status_code == 404
    data["evidence_upstream"].assert_called_once()


def test_assessment_context_deletion(
    presentation_client,
    database_session,
):
    data = presentation_client
    client = data["client"]

    path = attempt_path(data)
    presentation_id = UUID(path.removesuffix("/attempts").rsplit("/", 1)[1])

    hint = client.post(
        path.removesuffix("/attempts") + "/assistance",
        json={"assistance_id": str(uuid4())},
    )

    assert hint.status_code == 200

    attempt = client.post(
        path,
        json=attempt_request("5"),
    )

    assert attempt.status_code == 200

    event = DeletionRequestEvent.model_validate(
        {
            "event_id": str(uuid4()),
            "event_type": "LearningContextDeletionRequested",
            "schema_version": 1,
            "source": "identity-profile",
            "occurred_at": datetime.now(UTC),
            "data": {
                "learner_id": data["learner"]["learner_id"],
                "context_id": data["context"]["context_id"],
            },
        }
    )

    database_session.get(
        AssessmentPresentation,
        presentation_id,
    )

    if not database_session.in_transaction():
        database_session.begin()

    assert process_deletion_request(database_session, event) is True

    database_session.flush()

    assert (
        database_session.get(
            AssessmentPresentation,
            presentation_id,
            populate_existing=True,
        )
        is None
    )

    assert (
        database_session.get(
            AssessmentAttempt,
            UUID(attempt.json()["assessment_attempt_id"]),
            populate_existing=True,
        )
        is None
    )

    assert (
        database_session.get(
            AssistanceEvent,
            UUID(hint.json()["assistance_id"]),
            populate_existing=True,
        )
        is None
    )

    assert (
        database_session.get(
            AssessmentItem,
            UUID(data["item_id"]),
        )
        is not None
    )

    assert process_deletion_request(database_session, event) is False

    completions = [
        entry
        for entry in database_session.scalars(select(OutboxEvent)).all()
        if entry.payload["data"]["request_event_id"] == str(event.event_id)
    ]

    assert len(completions) == 1

    late_request = client.post(
        data["path"],
        json={**data["payload"], "allow_repeat": True},
    )

    assert late_request.status_code == 409


def test_conversational_tutoring(presentation_client, monkeypatch):
    from app.services import assessment_tutoring
    from app.services.conversational_tutoring import GuidanceDecision

    monkeypatch.setattr(
        assessment_tutoring,
        "choose_guidance",
        Mock(return_value=GuidanceDecision("hint", "model", "test-model")),
    )

    data = presentation_client
    client = data["client"]

    path = attempt_path(data)
    tutor_path = path.removesuffix("/attempts") + "/tutor"

    response = client.post(
        tutor_path,
        json={"request_id": str(uuid4())},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "active"

    for index, answer in enumerate(
        ["multiply", "add", "positive"],
        start=1,
    ):
        payload = {
            "request_id": str(uuid4()),
            "expected_turn": index,
            "response": answer,
        }

        response = client.post(tutor_path, json=payload)
        assert response.status_code == 200, response.text

        result = response.json()

        expected = "incorrect" if index == 1 else "correct"

        assert result["turns"][-1]["evaluation"] == expected

    assert result["status"] == "ready_for_answer"

    replay = client.post(tutor_path, json=payload)
    assert replay.json() == result

    history = client.get(tutor_path)
    assert history.json() == result

    data["evidence_upstream"].assert_not_called()

    attempt = client.post(path, json=attempt_request("5"))

    assert attempt.status_code == 200, attempt.text
    assert attempt.json()["is_correct"] is True
    assert attempt.json()["assistance_status"] == "assisted"


def test_diagnostic_first_verified_response_completes_without_assistance(presentation_client):
    data = presentation_client
    client = data["client"]
    data["evidence_upstream"].side_effect = acknowledge_evidence
    payload = {**data["payload"], "activity_type": "diagnostic"}

    assert client.post(data["path"], json={**payload, "allow_repeat": True}).status_code == 422

    response = client.post(data["path"], json=payload)
    assert response.status_code == 201
    presentation_path = f"{data['path']}/{response.json()['presentation_id']}"

    assert client.post(
        f"{presentation_path}/assistance", json={"assistance_id": str(uuid4())}
    ).status_code == 409
    assert client.post(
        f"{presentation_path}/tutor", json={"request_id": str(uuid4())}
    ).status_code == 409

    attempt_url = f"{presentation_path}/attempts"
    invalid = client.post(attempt_url, json=attempt_request("abc"))
    assert invalid.status_code == 200
    assert invalid.json()["grading_status"] == "invalid"
    assert client.get(presentation_path).json()["status"] == "active"

    wrong_payload = attempt_request("6")
    wrong = client.post(attempt_url, json=wrong_payload)
    assert wrong.status_code == 200
    assert wrong.json()["is_correct"] is False
    assert wrong.json()["evidence_status"] == "submitted"
    assert client.get(presentation_path).json()["status"] == "completed"
    submitted = data["evidence_upstream"].call_args.args[0]
    assert submitted.activity_type == "diagnostic"
    assert submitted.is_correct is False

    # A network retry is idempotent; a second graded attempt is not permitted.
    assert client.post(attempt_url, json=wrong_payload).json() == wrong.json()
    assert client.post(attempt_url, json=attempt_request("5")).status_code == 409
    assert client.post(data["path"], json=payload).status_code == 409

    history = client.get(data["path"]).json()["entries"]
    entry = next(
        item for item in history
        if item["assessment_attempt_id"] == wrong.json()["assessment_attempt_id"]
    )
    assert entry["activity_type"] == "diagnostic"
    assert entry["is_correct"] is False
    assert entry["presentation_status"] == "completed"
