from unittest.mock import Mock
from uuid import uuid4

import httpx2
import pytest

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_authoring_context,
)

ACCOUNT_ID = uuid4()
CURRICULUM_ID = uuid4()
OBJECTIVE_ID = uuid4()
SKILL_ID = uuid4()
SOURCE_ID = uuid4()

REVISION = 15


@pytest.fixture
def published():
    return {
        "curriculum": {
            "curriculum_id": str(CURRICULUM_ID),
            "draft_revision": REVISION,
            "status": "approved",
            "subject": "Mathematics",
            "created_by_account_id": str(ACCOUNT_ID),
        },
        "structure": {
            "curriculum_id": str(CURRICULUM_ID),
            "draft_revision": REVISION,
            "units": [
                {
                    "topics": [
                        {
                            "objectives": [
                                {
                                    "objective_id": str(OBJECTIVE_ID),
                                    "title": "Integer addition",
                                    "description": "Add signed integers.",
                                    "success_criteria": ["Calculate sums accurately."],
                                    "source_references": [
                                        {
                                            "source_id": str(SOURCE_ID),
                                            "segment_id": "segment-001",
                                            "derivation": "explicit",
                                        }
                                    ],
                                }
                            ]
                        }
                    ]
                }
            ],
        },
        "skill_mappings": {
            "curriculum_id": str(CURRICULUM_ID),
            "draft_revision": REVISION,
            "objectives": [
                {
                    "objective_id": str(OBJECTIVE_ID),
                    "resolution_status": "mapped",
                    "mappings": [
                        {
                            "mapping_id": str(uuid4()),
                            "skill_id": str(SKILL_ID),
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


def resolve(**overrides):
    arguments = {
        "account_id": ACCOUNT_ID,
        "curriculum_id": CURRICULUM_ID,
        "curriculum_revision": REVISION,
        "objective_id": OBJECTIVE_ID,
        "skill_id": SKILL_ID,
    }
    arguments.update(overrides)

    return resolve_authoring_context(
        "test-token",
        CurriculumIntelligenceSettings(),
        **arguments,
    )


def mock_response(monkeypatch, published):
    request = Mock(return_value=httpx2.Response(200, json=published))
    monkeypatch.setattr(httpx2, "get", request)
    return request


@pytest.mark.parametrize("alignment_type", ["direct", "partial"])
def test_resolve_scope(monkeypatch, published, alignment_type):
    published["skill_mappings"]["objectives"][0]["mappings"][0]["alignment_type"] = alignment_type

    request = mock_response(monkeypatch, published)
    result = resolve()

    assert result.scope.curriculum_id == CURRICULUM_ID
    assert result.scope.objective_id == OBJECTIVE_ID
    assert result.scope.skill_id == SKILL_ID
    assert result.scope.alignment_type == alignment_type
    assert result.scope.classification_skill_code == "MATH-003"
    assert result.objective.title == "Integer addition"
    assert len(result.scope.source_references) == 1

    reference = next(iter(result.scope.source_references))
    assert reference.source_id == SOURCE_ID
    assert reference.segment_id == "segment-001"

    assert request.call_args.kwargs["headers"] == {
        "Authorization": "Bearer test-token",
    }
    assert request.call_args.kwargs["follow_redirects"] is False
    assert request.call_args.kwargs["trust_env"] is False


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"account_id": uuid4()}, 403),
        ({"curriculum_revision": 999}, 409),
        ({"objective_id": uuid4()}, 404),
        ({"skill_id": uuid4()}, 422),
        ({"skill_id": None}, 422),
    ],
)
def test_invalid_scope(
    monkeypatch,
    published,
    overrides,
    expected_status,
):
    mock_response(monkeypatch, published)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve(**overrides)

    assert error.value.status_code == expected_status


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("skill_status", "retired"),
        ("review_status", "proposed"),
        ("review_status", "rejected"),
        ("alignment_type", "none"),
    ],
)
def test_ineligible_mapping(monkeypatch, published, field, value):
    mapping = published["skill_mappings"]["objectives"][0]["mappings"][0]
    mapping[field] = value

    mock_response(monkeypatch, published)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == 422


def test_unsupported_objective(monkeypatch, published):
    objective = published["skill_mappings"]["objectives"][0]
    objective["resolution_status"] = "unsupported"
    objective["mappings"] = []

    mock_response(monkeypatch, published)

    result = resolve(skill_id=None)

    assert result.scope.skill_id is None
    assert result.scope.alignment_type is None
    assert result.scope.classification_skill_code is None


def test_archived_curriculum(monkeypatch, published):
    published["curriculum"]["status"] = "archived"
    mock_response(monkeypatch, published)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == 409


def test_inconsistent_revision(monkeypatch, published):
    published["structure"]["draft_revision"] += 1
    mock_response(monkeypatch, published)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == 503


def test_missing_mapping_resolution(monkeypatch, published):
    published["skill_mappings"]["objectives"] = []
    mock_response(monkeypatch, published)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == 503


@pytest.mark.parametrize("status", [401, 403, 404, 409, 500])
def test_upstream_failure(monkeypatch, status):
    monkeypatch.setattr(
        httpx2,
        "get",
        Mock(return_value=httpx2.Response(status)),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == (503 if status == 500 else status)


def test_upstream_unavailable(monkeypatch):
    monkeypatch.setattr(
        httpx2,
        "get",
        Mock(side_effect=httpx2.ConnectError("Unavailable")),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve()

    assert error.value.status_code == 503
