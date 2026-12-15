"""Integration tests for hierarchy reconciliation and recovery."""

from unittest.mock import Mock

import pytest

from app.generation.hierarchy_reconciliation import reconcile_hierarchy
from app.generation.hierarchy_validation import validate_hierarchy
from app.generation.recovery import generate_with_validation
from app.generation.validation import CurriculumValidationError
from app.llm.provider import GenerationRequest, GenerationResult
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import FragmentDisposition


@pytest.fixture
def hierarchy():
    return CurriculumHierarchy.model_validate(
        {
            "units": [
                {
                    "title": "Algebra",
                    "derivation": "explicit",
                    "heading_fragment_ids": ["h1"],
                    "content_fragment_ids": ["c1"],
                },
                {
                    "title": "Geometry",
                    "derivation": "explicit",
                    "heading_fragment_ids": ["h2"],
                    "content_fragment_ids": ["c2"],
                },
            ],
            "rejected_headings": [],
            "shared_context_fragment_ids": [],
        }
    )


@pytest.fixture
def dispositions():
    return [
        FragmentDisposition(
            fragment_id=identifier,
            classification=classification,
            rationale="Reference classification",
        )
        for identifier, classification in [
            ("h1", "structural_heading"),
            ("h2", "structural_heading"),
            ("c1", "educational_concept"),
            ("c2", "educational_concept"),
        ]
    ]


def execute(hierarchy, dispositions, diagnostics):
    provider = Mock()

    provider.generate.return_value = GenerationResult(
        output=hierarchy,
        model="test-model",
        input_tokens=100,
        output_tokens=50,
        elapsed_seconds=0.1,
        completion_reason="stop",
    )

    result = generate_with_validation(
        provider=provider,
        request=GenerationRequest(
            system_prompt="Test system prompt",
            user_prompt="Test user prompt",
            response_schema=CurriculumHierarchy,
        ),
        validator=lambda output: validate_hierarchy(
            output,
            dispositions,
        ),
        max_corrective_retries=0,
        diagnostics=diagnostics,
        stage="hierarchy-identification",
        reconciler=reconcile_hierarchy,
    )

    return result


def test_valid_output_unchanged(hierarchy, dispositions):
    diagnostics = []

    result = execute(hierarchy, dispositions, diagnostics)

    assert result.output == hierarchy
    assert diagnostics[0]["status"] == "succeeded"
    assert diagnostics[0]["reconciliation_corrections"] == []


def test_duplicate_resolved_without_retry(hierarchy, dispositions):
    hierarchy.units[0].content_fragment_ids.append("c1")
    diagnostics = []

    result = execute(hierarchy, dispositions, diagnostics)

    assert result.output.units[0].content_fragment_ids == ["c1"]
    assert len(diagnostics) == 1
    assert diagnostics[0]["status"] == "succeeded"
    assert len(diagnostics[0]["reconciliation_corrections"]) == 1


def test_original_output_retained(hierarchy, dispositions):
    hierarchy.units[0].content_fragment_ids.append("c1")
    diagnostics = []

    execute(hierarchy, dispositions, diagnostics)

    assert diagnostics[0]["output"]["units"][0]["content_fragment_ids"] == ["c1", "c1"]

    assert diagnostics[0]["reconciled_output"]["units"][0]["content_fragment_ids"] == ["c1"]


def test_cross_unit_conflict_still_rejected(hierarchy, dispositions):
    hierarchy.units[1].content_fragment_ids.append("c1")
    diagnostics = []

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate hierarchy assignments",
    ):
        execute(hierarchy, dispositions, diagnostics)

    assert diagnostics[0]["status"] == "failed"
