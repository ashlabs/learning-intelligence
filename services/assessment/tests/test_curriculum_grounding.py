from dataclasses import replace
from hashlib import sha256
from unittest.mock import Mock
from uuid import uuid4

import httpx2
import pytest

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.curriculum_grounding import (
    MAX_GROUNDING_CHARACTERS,
    retrieve_grounding_excerpts,
)
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
)
from app.schemas.assessment_item import SourceSegmentReference
from app.services.item_admission import ResolvedAssessmentScope


@pytest.fixture
def scope():
    source_id = uuid4()

    return ResolvedAssessmentScope(
        curriculum_id=uuid4(),
        curriculum_revision=15,
        objective_id=uuid4(),
        curriculum_status="approved",
        subject="Mathematics",
        skill_id=uuid4(),
        alignment_type="direct",
        classification_skill_code="MATH-001",
        source_references=frozenset(
            {
                SourceSegmentReference(
                    source_id=source_id,
                    segment_id="page-1",
                ),
            }
        ),
    )


@pytest.fixture
def source(scope):
    reference = next(iter(scope.source_references))

    return {
        "source_id": str(reference.source_id),
        "curriculum_id": str(scope.curriculum_id),
        "extraction_segments": [
            {
                "segment_id": "page-1",
                "text": "Convert fractions, decimals and percentages.",
            },
            {
                "segment_id": "page-2",
                "text": "Unrelated curriculum content.",
            },
        ],
    }


def retrieve(scope):
    return retrieve_grounding_excerpts(
        "test-token",
        CurriculumIntelligenceSettings(),
        scope,
    )


def mock_source(monkeypatch, source):
    request = Mock(
        return_value=httpx2.Response(200, json=source),
    )
    monkeypatch.setattr(httpx2, "get", request)
    return request


def test_authoritative_excerpt(monkeypatch, scope, source):
    request = mock_source(monkeypatch, source)

    excerpts = retrieve(scope)

    assert len(excerpts) == 1
    assert excerpts[0].reference.segment_id == "page-1"

    expected_text = source["extraction_segments"][0]["text"]

    assert excerpts[0].text == expected_text
    assert excerpts[0].content_hash == sha256(expected_text.encode("utf-8")).hexdigest()

    request.assert_called_once()
    assert request.call_args.kwargs["headers"] == {
        "Authorization": "Bearer test-token",
    }
    assert request.call_args.kwargs["follow_redirects"] is False
    assert request.call_args.kwargs["trust_env"] is False


def test_objective_only_grounding(monkeypatch, scope):
    request = Mock()
    monkeypatch.setattr(httpx2, "get", request)

    scope = replace(scope, source_references=frozenset())

    assert retrieve(scope) == ()
    request.assert_not_called()


@pytest.mark.parametrize(
    "field",
    ["source_id", "curriculum_id"],
)
def test_inconsistent_identity(monkeypatch, scope, source, field):
    source[field] = str(uuid4())
    mock_source(monkeypatch, source)

    with pytest.raises(CurriculumIntegrationError) as error:
        retrieve(scope)

    assert error.value.status_code == 503


def test_missing_source_segment(monkeypatch, scope, source):
    source["extraction_segments"] = []
    mock_source(monkeypatch, source)

    with pytest.raises(CurriculumIntegrationError):
        retrieve(scope)


def test_duplicate_segments(monkeypatch, scope, source):
    source["extraction_segments"].append(
        source["extraction_segments"][0],
    )
    mock_source(monkeypatch, source)

    with pytest.raises(CurriculumIntegrationError):
        retrieve(scope)


def test_context_limit(monkeypatch, scope, source):
    source["extraction_segments"][0]["text"] = "x" * (MAX_GROUNDING_CHARACTERS + 1)
    mock_source(monkeypatch, source)

    with pytest.raises(CurriculumIntegrationError) as error:
        retrieve(scope)

    assert error.value.status_code == 422


@pytest.mark.parametrize("status", [401, 403, 404, 409, 500])
def test_source_service_failure(monkeypatch, scope, status):
    monkeypatch.setattr(
        httpx2,
        "get",
        Mock(return_value=httpx2.Response(status)),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        retrieve(scope)

    assert error.value.status_code == (503 if status == 500 else status)


def test_source_service_unavailable(monkeypatch, scope):
    monkeypatch.setattr(
        httpx2,
        "get",
        Mock(side_effect=httpx2.ConnectError("Unavailable")),
    )

    with pytest.raises(CurriculumIntegrationError) as error:
        retrieve(scope)

    assert error.value.status_code == 503
