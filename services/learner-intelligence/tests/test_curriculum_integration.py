from uuid import uuid4

import httpx2
import pytest

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_associated_curriculum,
)


@pytest.fixture
def curriculum_contract():
    learner_id = uuid4()
    context_id = uuid4()
    association_id = uuid4()
    curriculum_id = uuid4()

    arguments = {
        "access_token": "test-token",
        "settings": CurriculumIntelligenceSettings(
            base_url="http://curriculum.test",
        ),
        "learner_id": learner_id,
        "context_id": context_id,
        "association_id": association_id,
    }

    payload = {
        "learner_id": str(learner_id),
        "association": {
            "curriculum_association_id": str(association_id),
            "curriculum_id": str(curriculum_id),
            "learning_context_id": str(context_id),
            "status": "active",
        },
        "published": {
            "curriculum": {
                "curriculum_id": str(curriculum_id),
                "draft_revision": 15,
                "status": "approved",
            },
            "skill_mappings": {
                "curriculum_id": str(curriculum_id),
                "draft_revision": 15,
                "objectives": [
                    {
                        "objective_id": str(uuid4()),
                        "resolution_status": "mapped",
                        "mappings": [
                            {
                                "mapping_id": str(uuid4()),
                                "skill_id": str(uuid4()),
                                "skill_code": "MATH-001",
                                "skill_status": "active",
                                "alignment_type": "direct",
                                "review_status": "approved",
                            }
                        ],
                    }
                ],
            },
        },
    }

    return arguments, payload


def test_resolve_associated_curriculum(monkeypatch, curriculum_contract):
    arguments, payload = curriculum_contract

    def mock_get(url, *, headers, timeout):
        assert url == (
            "http://curriculum.test/api/v1"
            f"/learners/{arguments['learner_id']}"
            f"/contexts/{arguments['context_id']}"
            f"/curriculum-associations/{arguments['association_id']}"
            "/published"
        )
        assert headers["Authorization"] == "Bearer test-token"
        assert timeout > 0
        return httpx2.Response(200, json=payload)

    monkeypatch.setattr(httpx2, "get", mock_get)

    result = resolve_associated_curriculum(**arguments)

    assert result.learner_id == arguments["learner_id"]
    assert result.published.curriculum.draft_revision == 15

    mapping = result.published.skill_mappings.objectives[0].mappings[0]
    assert mapping.skill_code == "MATH-001"


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [
        (401, 401),
        (403, 403),
        (404, 404),
        (409, 409),
        (500, 503),
        (503, 503),
    ],
)
def test_upstream_error(
    monkeypatch,
    curriculum_contract,
    upstream_status,
    expected_status,
):
    arguments, _ = curriculum_contract

    monkeypatch.setattr(
        httpx2,
        "get",
        lambda *args, **kwargs: httpx2.Response(upstream_status),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve_associated_curriculum(**arguments)

    assert error.value.status_code == expected_status


@pytest.mark.parametrize(
    "path",
    [
        ("learner_id",),
        ("association", "learning_context_id"),
        ("association", "curriculum_association_id"),
        ("association", "curriculum_id"),
        ("published", "skill_mappings", "curriculum_id"),
        ("published", "skill_mappings", "draft_revision"),
    ],
)
def test_inconsistent_response(monkeypatch, curriculum_contract, path):
    arguments, payload = curriculum_contract

    target = payload
    for key in path[:-1]:
        target = target[key]

    target[path[-1]] = 99 if path[-1] == "draft_revision" else str(uuid4())

    monkeypatch.setattr(
        httpx2,
        "get",
        lambda *args, **kwargs: httpx2.Response(200, json=payload),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve_associated_curriculum(**arguments)

    assert error.value.status_code == 503


def test_invalid_response(monkeypatch, curriculum_contract):
    arguments, _ = curriculum_contract

    monkeypatch.setattr(
        httpx2,
        "get",
        lambda *args, **kwargs: httpx2.Response(200, json={}),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve_associated_curriculum(**arguments)

    assert error.value.status_code == 503


def test_curriculum_service_unavailable(monkeypatch, curriculum_contract):
    arguments, _ = curriculum_contract

    def mock_get(*args, **kwargs):
        raise httpx2.RequestError("Connection unavailable")

    monkeypatch.setattr(httpx2, "get", mock_get)

    with pytest.raises(CurriculumIntegrationError) as error:
        resolve_associated_curriculum(**arguments)

    assert error.value.status_code == 503
