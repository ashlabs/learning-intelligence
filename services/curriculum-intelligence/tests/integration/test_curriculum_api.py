"""HTTP API integration tests for curriculum management."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.main import create_app
from app.models.canonical_skill import CanonicalSkill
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
