"""HTTP API integration tests for curriculum management."""

from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies import get_active_account, get_verified_learner_context
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount, VerifiedLearnerContext
from app.main import create_app
from app.models.canonical_skill import CanonicalSkill, CanonicalSkillStatus
from app.services.curriculum_source import upload_source
from app.services.document_processing import process_next_extraction
from app.services.processing_job import schedule_extraction
from app.storage.documents import LocalDocumentStorage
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


@pytest.fixture
def extracted_curriculum(client, account, curriculum, database_session, tmp_path):
    session = database_session
    curriculum_id = UUID(curriculum["curriculum_id"])
    storage = LocalDocumentStorage(str(tmp_path))

    source, _ = upload_source(
        session=session,
        storage=storage,
        account_id=account.account_id,
        curriculum_id=curriculum_id,
        expected_revision=0,
        filename="syllabus.txt",
        content=b"Addition and subtraction of integers",
        max_file_size_bytes=1024,
    )

    schedule_extraction(
        session,
        account.account_id,
        curriculum_id,
        source.source_id,
        1,
    )

    process_next_extraction(session, storage)

    response = client.get(f"{BASE_URL}/{curriculum_id}")
    assert response.status_code == 200
    assert response.json()["draft_revision"] == 2

    return response.json()


def test_schedule_structure_generation(client, extracted_curriculum):
    url = f"{BASE_URL}/{extracted_curriculum['curriculum_id']}"

    assert client.get(f"{url}/generation-status").json() is None

    response = client.post(
        f"{url}/generate-structure",
        json={"expected_revision": 2},
    )

    assert response.status_code == 202

    job = response.json()

    assert job["status"] == "pending"
    assert job["operation_type"] == "structure_generation"
    assert job["input_revision"] == 2

    response = client.get(f"{url}/generation-status")

    assert response.status_code == 200
    assert response.json() == job


def test_structure_review(client, curriculum):
    url = f"{BASE_URL}/{curriculum['curriculum_id']}/structure"

    response = client.get(url)

    assert response.status_code == 200
    assert response.json()["units"] == []

    response = client.put(
        url,
        json={
            "expected_revision": 0,
            "units": [
                {
                    "title": "Integers",
                    "topics": [
                        {
                            "title": "Addition",
                            "objectives": [
                                {
                                    "title": "Add integers",
                                    "description": "Calculate integer sums",
                                    "success_criteria": ["Add signed integers"],
                                }
                            ],
                        }
                    ],
                }
            ],
        },
    )

    assert response.status_code == 200

    structure = response.json()

    assert structure["draft_revision"] == 1
    assert structure["units"][0]["unit_id"] is not None
    assert client.get(url).json() == structure

    response = client.put(
        url,
        json={
            "expected_revision": 0,
            "units": [],
        },
    )

    assert response.status_code == 409
    assert client.get(url).json() == structure


def test_generation_without_sources(client, curriculum):
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/generate-structure",
        json={"expected_revision": 0},
    )

    assert response.status_code == 409


def test_generation_requires_overwrite(client, extracted_curriculum):
    url = f"{BASE_URL}/{extracted_curriculum['curriculum_id']}"

    response = client.put(
        f"{url}/structure",
        json={
            "expected_revision": 2,
            "units": [{"title": "Integers"}],
        },
    )

    assert response.status_code == 200

    response = client.post(
        f"{url}/generate-structure",
        json={"expected_revision": 3},
    )

    assert response.status_code == 409

    response = client.post(
        f"{url}/generate-structure",
        json={
            "expected_revision": 3,
            "overwrite_existing": True,
        },
    )

    assert response.status_code == 202


@pytest.mark.parametrize(
    "method,endpoint,payload",
    [
        ("GET", "structure", None),
        ("GET", "generation-status", None),
        ("POST", "generate-structure", {"expected_revision": 0}),
        ("PUT", "structure", {"expected_revision": 0, "units": []}),
    ],
)
def test_unauthorized_structure_access(client, application, curriculum, method, endpoint, payload):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    url = f"{BASE_URL}/{curriculum['curriculum_id']}/{endpoint}"

    response = client.request(method, url, json=payload)

    assert response.status_code == 404


def test_invalid_structure_source_reference(client, curriculum):
    url = f"{BASE_URL}/{curriculum['curriculum_id']}/structure"

    response = client.put(
        url,
        json={
            "expected_revision": 0,
            "units": [
                {
                    "title": "Integers",
                    "source_references": [
                        {
                            "source_id": str(uuid4()),
                            "segment_id": "invalid-segment",
                            "derivation": "manual",
                        }
                    ],
                }
            ],
        },
    )

    assert response.status_code == 422
    assert client.get(url).json()["units"] == []


@pytest.fixture
def prerequisite_curriculum(client, extracted_curriculum):
    curriculum_id = extracted_curriculum["curriculum_id"]

    response = client.put(
        f"{BASE_URL}/{curriculum_id}/structure",
        json={
            "expected_revision": 2,
            "units": [
                {
                    "title": "Mathematics",
                    "topics": [
                        {
                            "title": "Integers",
                            "objectives": [
                                {
                                    "title": title,
                                    "description": title,
                                    "success_criteria": ["Demonstrate proficiency"],
                                }
                                for title in [
                                    "Add integers",
                                    "Solve equations",
                                ]
                            ],
                        }
                    ],
                }
            ],
        },
    )

    assert response.status_code == 200
    return response.json()


def test_schedule_prerequisite_generation(client, prerequisite_curriculum):
    curriculum = prerequisite_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    assert client.get(f"{url}/prerequisite-generation-status").json() is None

    response = client.post(
        f"{url}/generate-prerequisites",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 202

    job = response.json()

    assert job["operation_type"] == "prerequisite_generation"
    assert job["status"] == "pending"

    assert client.get(f"{url}/prerequisite-generation-status").json() == job


def test_prerequisite_review(client, prerequisite_curriculum):
    curriculum = prerequisite_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}/prerequisites"

    objectives = curriculum["units"][0]["topics"][0]["objectives"]

    response = client.get(url)

    assert response.status_code == 200
    assert response.json()["prerequisites"] == []

    content = {
        "objective_id": objectives[1]["objective_id"],
        "prerequisite_objective_id": objectives[0]["objective_id"],
        "dependency_type": "required",
        "rationale": "Integer arithmetic supports equation solving.",
    }

    response = client.put(
        url,
        json={
            "expected_revision": curriculum["draft_revision"],
            "prerequisites": [content],
        },
    )

    assert response.status_code == 200

    graph = response.json()

    assert graph["prerequisites"][0]["provenance_type"] == "manual"
    assert client.get(url).json() == graph

    response = client.put(
        url,
        json={
            "expected_revision": curriculum["draft_revision"],
            "prerequisites": [],
        },
    )

    assert response.status_code == 409

    # Attempt a self-dependency at the current revision.
    content["prerequisite_objective_id"] = content["objective_id"]

    response = client.put(
        url,
        json={
            "expected_revision": graph["draft_revision"],
            "prerequisites": [content],
        },
    )

    assert response.status_code == 422
    assert client.get(url).json() == graph


def test_prerequisite_generation_requires_objectives(client, extracted_curriculum):
    url = f"{BASE_URL}/{extracted_curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/generate-prerequisites",
        json={"expected_revision": extracted_curriculum["draft_revision"]},
    )

    assert response.status_code == 409


def test_prerequisite_generation_requires_overwrite(client, prerequisite_curriculum):
    curriculum = prerequisite_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    objectives = curriculum["units"][0]["topics"][0]["objectives"]

    response = client.put(
        f"{url}/prerequisites",
        json={
            "expected_revision": curriculum["draft_revision"],
            "prerequisites": [
                {
                    "objective_id": objectives[1]["objective_id"],
                    "prerequisite_objective_id": objectives[0]["objective_id"],
                    "dependency_type": "required",
                    "rationale": "Foundational arithmetic.",
                }
            ],
        },
    )

    assert response.status_code == 200

    revision = response.json()["draft_revision"]

    response = client.post(
        f"{url}/generate-prerequisites",
        json={"expected_revision": revision},
    )

    assert response.status_code == 409

    response = client.post(
        f"{url}/generate-prerequisites",
        json={
            "expected_revision": revision,
            "overwrite_existing": True,
        },
    )

    assert response.status_code == 202


@pytest.mark.parametrize(
    "method,endpoint,payload",
    [
        ("GET", "prerequisites", None),
        ("GET", "prerequisite-generation-status", None),
        ("POST", "generate-prerequisites", {"expected_revision": 0}),
        ("PUT", "prerequisites", {"expected_revision": 0, "prerequisites": []}),
    ],
)
def test_unauthorized_prerequisite_access(
    client, application, curriculum, method, endpoint, payload
):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    url = f"{BASE_URL}/{curriculum['curriculum_id']}/{endpoint}"

    response = client.request(method, url, json=payload)

    assert response.status_code == 404


@pytest.fixture
def skill_mapping_curriculum(client, curriculum, prerequisite_curriculum, database_session):
    seed_canonical_skills(database_session)
    database_session.commit()

    url = f"{BASE_URL}/{curriculum['curriculum_id']}"
    response = client.get(f"{url}/skill-mappings")

    assert response.status_code == 200
    return response.json()


def test_retrieve_skill_mappings(skill_mapping_curriculum):
    objectives = skill_mapping_curriculum["objectives"]

    assert len(objectives) == 2
    assert all(objective["resolution_status"] == "pending" for objective in objectives)
    assert all(not objective["mappings"] for objective in objectives)


def test_schedule_skill_mapping_generation(client, skill_mapping_curriculum):
    curriculum = skill_mapping_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/generate-skill-mappings",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 202
    job = response.json()

    response = client.get(f"{url}/skill-mapping-generation-status")

    assert response.status_code == 200
    assert response.json()["job_id"] == job["job_id"]


def test_review_objective_skill_mapping(
    client, account, skill_mapping_curriculum, database_session
):
    curriculum = skill_mapping_curriculum
    objective = curriculum["objectives"][0]

    skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
    )

    url = (
        f"{BASE_URL}/{curriculum['curriculum_id']}"
        f"/objectives/{objective['objective_id']}/skill-mappings"
    )

    payload = {
        "expected_revision": curriculum["draft_revision"],
        "resolution_status": "mapped",
        "resolution_rationale": "Reviewed canonical skill alignment.",
        "mappings": [
            {
                "skill_id": str(skill.skill_id),
                "alignment_type": "direct",
                "rationale": "Direct skill alignment.",
                "review_status": "approved",
            }
        ],
    }

    response = client.put(url, json=payload)

    assert response.status_code == 200

    result = response.json()
    reviewed = result["objectives"][0]

    assert result["draft_revision"] == curriculum["draft_revision"] + 1
    assert reviewed["resolution_status"] == "mapped"
    assert reviewed["reviewed_by_account_id"] == str(account.account_id)
    assert reviewed["mappings"][0]["mapping_method"] == "manual"
    assert reviewed["mappings"][0]["review_status"] == "approved"

    assert client.put(url, json=payload).status_code == 409


def test_invalid_skill_mapping_review(client, skill_mapping_curriculum):
    curriculum = skill_mapping_curriculum
    objective = curriculum["objectives"][0]

    response = client.put(
        f"{BASE_URL}/{curriculum['curriculum_id']}"
        f"/objectives/{objective['objective_id']}/skill-mappings",
        json={
            "expected_revision": curriculum["draft_revision"],
            "resolution_status": "mapped",
            "resolution_rationale": "Invalid mapped resolution.",
            "mappings": [],
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "endpoint"),
    [
        ("GET", "/skill-mappings"),
        ("GET", "/skill-mapping-generation-status"),
        ("POST", "/generate-skill-mappings"),
        ("PUT", "/objectives/{objective_id}/skill-mappings"),
    ],
)
def test_unauthorized_skill_mapping_access(
    client, application, skill_mapping_curriculum, method, endpoint
):
    curriculum = skill_mapping_curriculum

    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    endpoint = endpoint.format(objective_id=curriculum["objectives"][0]["objective_id"])

    payload = {"expected_revision": curriculum["draft_revision"]}

    if method == "PUT":
        payload.update(
            resolution_status="unsupported",
            resolution_rationale="Unauthorized review.",
            mappings=[],
        )

    kwargs = {"json": payload} if method in ("POST", "PUT") else {}

    response = client.request(
        method,
        f"{BASE_URL}/{curriculum['curriculum_id']}{endpoint}",
        **kwargs,
    )

    assert response.status_code == 404


@pytest.fixture
def publication_ready_curriculum(client, skill_mapping_curriculum, database_session):
    curriculum = skill_mapping_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
    )

    other_skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-005")
    )

    objective = curriculum["objectives"][0]

    response = client.put(
        f"{url}/objectives/{objective['objective_id']}/skill-mappings",
        json={
            "expected_revision": curriculum["draft_revision"],
            "resolution_status": "mapped",
            "resolution_rationale": "Reviewed alignment.",
            "mappings": [
                {
                    "skill_id": str(skill.skill_id),
                    "alignment_type": "direct",
                    "rationale": "Approved alignment.",
                    "review_status": "approved",
                },
                {
                    "skill_id": str(other_skill.skill_id),
                    "alignment_type": "partial",
                    "rationale": "Insufficient alignment.",
                    "review_status": "rejected",
                },
            ],
        },
    )

    assert response.status_code == 200
    curriculum = response.json()

    objective = curriculum["objectives"][1]

    response = client.put(
        f"{url}/objectives/{objective['objective_id']}/skill-mappings",
        json={
            "expected_revision": curriculum["draft_revision"],
            "resolution_status": "unsupported",
            "resolution_rationale": "No applicable canonical skill.",
            "mappings": [],
        },
    )

    assert response.status_code == 200

    return response.json()


def test_empty_curriculum_not_ready(client, curriculum):
    response = client.get(f"{BASE_URL}/{curriculum['curriculum_id']}/readiness")

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert "INCOMPLETE_STRUCTURE" in {issue["code"] for issue in response.json()["issues"]}


def test_unreviewed_curriculum_not_ready(client, skill_mapping_curriculum):
    curriculum = skill_mapping_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.get(f"{url}/readiness")

    assert response.status_code == 200
    assert response.json()["ready"] is False

    codes = {issue["code"] for issue in response.json()["issues"]}

    assert "UNRESOLVED_OBJECTIVES" in codes
    assert "UNREVIEWED_OBJECTIVES" in codes

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 409


def test_curriculum_publication_lifecycle(client, account, publication_ready_curriculum):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"
    revision = curriculum["draft_revision"]

    response = client.get(f"{url}/readiness")

    assert response.status_code == 200
    assert response.json()["ready"] is True
    assert response.json()["issues"] == []

    assert client.get(f"{url}/published").status_code == 409

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": revision},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "in_review"

    revision += 1
    assert response.json()["draft_revision"] == revision

    response = client.post(
        f"{url}/approve",
        json={
            "expected_revision": revision,
            "prerequisites_reviewed": True,
        },
    )

    assert response.status_code == 200

    approved = response.json()

    assert approved["status"] == "approved"
    assert approved["approved_at"] is not None
    assert approved["approved_by_account_id"] == str(account.account_id)
    assert approved["draft_revision"] == revision

    response = client.get(f"{url}/published")

    assert response.status_code == 200

    published = response.json()

    assert published["curriculum"] == approved
    assert published["structure"] == client.get(f"{url}/structure").json()
    assert published["prerequisites"] == client.get(f"{url}/prerequisites").json()

    mappings = published["skill_mappings"]["objectives"][0]["mappings"]

    assert len(mappings) == 1
    assert mappings[0]["review_status"] == "approved"
    assert mappings[0]["skill_code"] == "MATH-003"

    response = client.post(
        f"{url}/archive",
        json={"expected_revision": revision},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "archived"
    assert response.json()["draft_revision"] == revision

    response = client.get(f"{url}/published")

    assert response.status_code == 200
    assert response.json()["curriculum"]["status"] == "archived"


def test_publication_review_cycle(client, publication_ready_curriculum):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"
    revision = curriculum["draft_revision"]

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": revision},
    )

    assert response.status_code == 200
    first_review_revision = response.json()["draft_revision"]

    response = client.post(
        f"{url}/return-to-draft",
        json={"expected_revision": first_review_revision},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "draft"

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": response.json()["draft_revision"]},
    )

    assert response.status_code == 200
    assert response.json()["draft_revision"] > first_review_revision

    response = client.post(
        f"{url}/approve",
        json={
            "expected_revision": first_review_revision,
            "prerequisites_reviewed": True,
        },
    )

    assert response.status_code == 409


def test_publication_requires_confirmation(client, publication_ready_curriculum):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 200
    revision = response.json()["draft_revision"]

    assert (
        client.post(
            f"{url}/approve",
            json={"expected_revision": revision},
        ).status_code
        == 422
    )

    assert (
        client.post(
            f"{url}/approve",
            json={
                "expected_revision": revision,
                "prerequisites_reviewed": False,
            },
        ).status_code
        == 422
    )

    assert client.get(url).json()["status"] == "in_review"


def test_publication_rejects_retired_skill(client, publication_ready_curriculum, database_session):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 200
    revision = response.json()["draft_revision"]

    skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
    )

    skill.status = CanonicalSkillStatus.RETIRED
    database_session.commit()

    response = client.post(
        f"{url}/approve",
        json={
            "expected_revision": revision,
            "prerequisites_reviewed": True,
        },
    )

    assert response.status_code == 409
    assert "INACTIVE_CANONICAL_SKILLS" in {
        issue["code"] for issue in response.json()["detail"]["issues"]
    }

    assert client.get(url).json()["status"] == "in_review"


def test_publication_blocked_by_active_job(client, skill_mapping_curriculum):
    curriculum = skill_mapping_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/generate-skill-mappings",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 202

    response = client.get(f"{url}/readiness")

    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert "ACTIVE_PROCESSING_JOB" in {issue["code"] for issue in response.json()["issues"]}


@pytest.mark.parametrize(
    ("method", "endpoint"),
    [
        ("GET", "readiness"),
        ("GET", "published"),
        ("POST", "submit-for-review"),
        ("POST", "return-to-draft"),
        ("POST", "approve"),
        ("POST", "archive"),
    ],
)
def test_unauthorized_publication_access(client, application, curriculum, method, endpoint):
    another_account = ActiveAccount(
        account_id=uuid4(),
        status="active",
    )

    application.dependency_overrides[get_active_account] = lambda: another_account

    payload = {"expected_revision": curriculum["draft_revision"]}

    if endpoint == "approve":
        payload["prerequisites_reviewed"] = True

    kwargs = {"json": payload} if method == "POST" else {}

    response = client.request(
        method,
        f"{BASE_URL}/{curriculum['curriculum_id']}/{endpoint}",
        **kwargs,
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "target_status",
    ["in_review", "approved", "archived"],
)
def test_publication_immutability(client, publication_ready_curriculum, target_status):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"
    objective_id = curriculum["objectives"][0]["objective_id"]

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": curriculum["draft_revision"]},
    )

    assert response.status_code == 200
    revision = response.json()["draft_revision"]

    if target_status in {"approved", "archived"}:
        response = client.post(
            f"{url}/approve",
            json={
                "expected_revision": revision,
                "prerequisites_reviewed": True,
            },
        )

        assert response.status_code == 200

    if target_status == "archived":
        response = client.post(
            f"{url}/archive",
            json={"expected_revision": revision},
        )

        assert response.status_code == 200

    assert response.json()["status"] == target_status

    original = {
        suffix: client.get(f"{url}{suffix}").json()
        for suffix in ("", "/structure", "/prerequisites", "/skill-mappings")
    }

    mutations = [
        ("PATCH", "", {"title": "Modified curriculum"}),
        ("PUT", "/structure", {"units": []}),
        ("PUT", "/prerequisites", {"prerequisites": []}),
        ("POST", "/generate-structure", {}),
        ("POST", "/generate-prerequisites", {}),
        ("POST", "/generate-skill-mappings", {}),
        (
            "PUT",
            f"/objectives/{objective_id}/skill-mappings",
            {
                "resolution_status": "unsupported",
                "resolution_rationale": "Attempted modification.",
                "mappings": [],
            },
        ),
    ]

    for method, endpoint, payload in mutations:
        response = client.request(
            method,
            f"{url}{endpoint}",
            json={
                "expected_revision": revision,
                **payload,
            },
        )

        assert response.status_code == 409, f"{method} {endpoint}: {response.text}"

    response = client.delete(url, params={"expected_revision": revision})

    assert response.status_code == 409

    if target_status in {"approved", "archived"}:
        response = client.post(
            f"{url}/return-to-draft",
            json={"expected_revision": revision},
        )

        assert response.status_code == 409

    for suffix, expected in original.items():
        assert client.get(f"{url}{suffix}").json() == expected

    sources_url = f"{url}/sources"

    response = client.get(sources_url)
    assert response.status_code == 200

    sources = response.json()
    assert sources

    source_id = sources[0]["source_id"]

    response = client.post(
        sources_url,
        files={"file": ("blocked.txt", b"New syllabus content", "text/plain")},
        data={"expected_revision": revision},
    )

    assert response.status_code == 409

    response = client.post(
        f"{sources_url}/{source_id}/extract",
        json={"expected_revision": revision},
    )

    assert response.status_code == 409

    response = client.delete(
        f"{sources_url}/{source_id}",
        params={"expected_revision": revision},
    )

    assert response.status_code == 409

    assert client.get(sources_url).json() == sources
    assert client.get(url).json() == original[""]


@pytest.fixture
def association_context(application, account):
    context = VerifiedLearnerContext(
        learner_id=uuid4(),
        context_id=uuid4(),
        learner_status="active",
        context_status="active",
    )

    def authorize(learner_id: UUID, context_id: UUID):
        if learner_id != context.learner_id or context_id != context.context_id:
            raise HTTPException(
                status_code=404,
                detail="Learner context not found",
            )

        return context

    application.dependency_overrides[get_verified_learner_context] = authorize

    url = (
        f"/api/v1/learners/{context.learner_id}"
        f"/contexts/{context.context_id}/curriculum-associations"
    )

    return context, url


@pytest.fixture
def approved_curriculum_for_association(client, publication_ready_curriculum):
    curriculum = publication_ready_curriculum
    url = f"{BASE_URL}/{curriculum['curriculum_id']}"

    response = client.post(
        f"{url}/submit-for-review",
        json={"expected_revision": curriculum["draft_revision"]},
    )
    assert response.status_code == 200

    response = client.post(
        f"{url}/approve",
        json={
            "expected_revision": response.json()["draft_revision"],
            "prerequisites_reviewed": True,
        },
    )
    assert response.status_code == 200

    return response.json()


def test_create_and_retrieve_curriculum_association(
    client, association_context, approved_curriculum_for_association
):
    context, url = association_context
    curriculum = approved_curriculum_for_association

    response = client.post(url, json={"curriculum_id": curriculum["curriculum_id"]})

    assert response.status_code == 201
    association = response.json()
    association_id = association["curriculum_association_id"]

    assert association["status"] == "active"
    assert association["learning_context_id"] == str(context.context_id)

    assert client.get(url).json() == [association]
    assert client.get(f"{url}/{association_id}").json() == association

    response = client.get(f"{url}/{association_id}/published")

    assert response.status_code == 200
    result = response.json()

    assert result["learner_id"] == str(context.learner_id)
    assert result["association"] == association
    assert result["published"]["curriculum"] == curriculum


def test_duplicate_association_rejected(
    client, association_context, approved_curriculum_for_association
):
    _, url = association_context
    payload = {"curriculum_id": approved_curriculum_for_association["curriculum_id"]}

    assert client.post(url, json=payload).status_code == 201
    assert client.post(url, json=payload).status_code == 409


def test_draft_curriculum_cannot_be_associated(client, association_context, curriculum):
    _, url = association_context

    response = client.post(url, json={"curriculum_id": curriculum["curriculum_id"]})

    assert response.status_code == 409


@pytest.mark.parametrize("status_field", ["learner_status", "context_status"])
def test_inactive_context_rejects_association(
    client,
    application,
    association_context,
    approved_curriculum_for_association,
    status_field,
):
    context, url = association_context
    inactive = context.model_copy(update={status_field: "archived"})

    application.dependency_overrides[get_verified_learner_context] = lambda: inactive

    response = client.post(
        url,
        json={"curriculum_id": approved_curriculum_for_association["curriculum_id"]},
    )

    assert response.status_code == 409


def test_nonowner_cannot_create_association(
    client,
    application,
    association_context,
    approved_curriculum_for_association,
):
    _, url = association_context

    application.dependency_overrides[get_active_account] = lambda: ActiveAccount(
        account_id=uuid4(), status="active"
    )

    response = client.post(
        url,
        json={"curriculum_id": approved_curriculum_for_association["curriculum_id"]},
    )

    assert response.status_code == 404


def test_authorized_nonowner_can_retrieve_associated_curriculum(
    client,
    application,
    association_context,
    approved_curriculum_for_association,
):
    _, url = association_context
    curriculum_id = approved_curriculum_for_association["curriculum_id"]

    response = client.post(url, json={"curriculum_id": curriculum_id})
    assert response.status_code == 201

    association_id = response.json()["curriculum_association_id"]

    another_account = ActiveAccount(account_id=uuid4(), status="active")
    application.dependency_overrides[get_active_account] = lambda: another_account

    assert client.get(f"{BASE_URL}/{curriculum_id}/published").status_code == 404

    assert client.get(f"{url}/{association_id}/published").status_code == 200


def test_association_cannot_be_accessed_from_another_context(
    client,
    application,
    association_context,
    approved_curriculum_for_association,
):
    context, url = association_context

    response = client.post(
        url,
        json={"curriculum_id": approved_curriculum_for_association["curriculum_id"]},
    )
    assert response.status_code == 201

    association_id = response.json()["curriculum_association_id"]

    another_context = context.model_copy(update={"context_id": uuid4()})

    application.dependency_overrides[get_verified_learner_context] = lambda: another_context

    other_url = (
        f"/api/v1/learners/{another_context.learner_id}"
        f"/contexts/{another_context.context_id}/curriculum-associations"
    )

    assert client.get(other_url).json() == []
    assert client.get(f"{other_url}/{association_id}").status_code == 404
    assert client.get(f"{other_url}/{association_id}/published").status_code == 404


def test_association_rejects_invalid_dates(
    client, association_context, approved_curriculum_for_association
):
    _, url = association_context

    response = client.post(
        url,
        json={
            "curriculum_id": approved_curriculum_for_association["curriculum_id"],
            "start_date": "2026-12-31",
            "end_date": "2026-12-01",
        },
    )

    assert response.status_code == 422


def test_class_assignment_requires_staff_scope(
    client, association_context, approved_curriculum_for_association
):
    context, url = association_context
    context.school_class_id = uuid4()
    payload = {"curriculum_id": approved_curriculum_for_association["curriculum_id"]}
    response = client.post(url, json=payload)
    assert response.status_code == 403

    context.can_manage_school_assignment = True
    assigned = client.post(url, json=payload)
    assert assigned.status_code == 201

    # Student/parent access permits reading the assigned publication, not assigning.
    context.can_manage_school_assignment = False
    assert client.get(url).json() == [assigned.json()]
    association_id = assigned.json()["curriculum_association_id"]
    assert client.get(f"{url}/{association_id}/published").status_code == 200
    assert client.post(url, json=payload).status_code == 403


def test_unit_milestones_at_school_assignment(
    client, association_context, approved_curriculum_for_association
):
    context, url = association_context
    curriculum_id = approved_curriculum_for_association["curriculum_id"]
    published = client.get(f"{BASE_URL}/{curriculum_id}/published").json()
    unit_id = published["structure"]["units"][0]["unit_id"]
    valid = {"unit_id": unit_id, "target_date": "2027-01-15"}
    payload = {
        "curriculum_id": curriculum_id,
        "start_date": "2027-01-01",
        "end_date": "2027-01-31",
        "unit_milestones": [valid],
    }

    assert client.post(url, json=payload).status_code == 403
    context.school_class_id = uuid4()
    context.can_manage_school_assignment = True

    for milestones in (
        [valid, valid],
        [{"unit_id": str(uuid4()), "target_date": "2027-01-15"}],
        [{"unit_id": unit_id, "target_date": "2026-12-31"}],
        [{"unit_id": unit_id, "target_date": "2027-02-01"}],
    ):
        response = client.post(url, json={**payload, "unit_milestones": milestones})
        assert response.status_code == 422

    assigned = client.post(url, json=payload)
    assert assigned.status_code == 201
    assert assigned.json()["unit_milestones"] == [valid]
    association_id = assigned.json()["curriculum_association_id"]
    assert client.get(f"{url}/{association_id}/published").json()["association"][
        "unit_milestones"
    ] == [valid]


def test_update_unit_milestones_requires_class_scope(
    client, application, association_context, approved_curriculum_for_association
):
    context, url = association_context
    context.school_class_id = uuid4()
    context.can_manage_school_assignment = True
    curriculum_id = approved_curriculum_for_association["curriculum_id"]
    published = client.get(f"{BASE_URL}/{curriculum_id}/published").json()
    unit_id = published["structure"]["units"][0]["unit_id"]
    response = client.post(
        url,
        json={
            "curriculum_id": curriculum_id,
            "start_date": "2027-01-01",
            "end_date": "2027-01-31",
        },
    )
    assert response.status_code == 201
    association_id = response.json()["curriculum_association_id"]
    endpoint = f"{url}/{association_id}/milestones"
    milestones = [{"unit_id": unit_id, "target_date": "2027-01-20"}]
    payload = {"unit_milestones": milestones}

    invalid = client.patch(
        endpoint, json={"unit_milestones": [{"unit_id": unit_id, "target_date": "2027-02-01"}]}
    )
    assert invalid.status_code == 422
    assert client.patch(endpoint, json=payload).json()["unit_milestones"] == milestones

    context.can_manage_school_assignment = False
    assert client.patch(endpoint, json={"unit_milestones": []}).status_code == 403
    assert client.get(f"{url}/{association_id}").json()["unit_milestones"] == milestones

    # An educator from another verified class context cannot modify this assignment.
    other_context = context.model_copy(
        update={
            "context_id": uuid4(),
            "school_class_id": uuid4(),
            "can_manage_school_assignment": True,
        }
    )
    application.dependency_overrides[get_verified_learner_context] = lambda: other_context
    other_endpoint = (
        f"/api/v1/learners/{other_context.learner_id}/contexts/{other_context.context_id}"
        f"/curriculum-associations/{association_id}/milestones"
    )
    assert client.patch(other_endpoint, json=payload).status_code == 404

    context.can_manage_school_assignment = True
    application.dependency_overrides[get_verified_learner_context] = lambda: context
    cleared = client.patch(endpoint, json={"unit_milestones": []})
    assert cleared.status_code == 200
    assert cleared.json()["unit_milestones"] == []
