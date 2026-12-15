"""Regression tests using recorded curriculum generation responses."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.core.config import CurriculumGenerationSettings
from app.generation.curriculum import CurriculumGenerator
from app.llm.provider import GenerationResult
from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import InventoryUnit
from app.schemas.fragment_classification import FragmentClassificationResult


FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "curriculum_generation"

pytestmark = pytest.mark.skipif(
    not all(
        (FIXTURE_DIRECTORY / filename).is_file()
        for filename in (
            "math7_input.json",
            "math7_attempts.json",
            "bennett_input.json",
            "bennett_attempts.json",
        )
    ),
    reason="Local recorded evaluation fixtures unavailable",
)


def load_fixture(filename):
    """Load a recorded experiment artifact."""
    return json.loads((FIXTURE_DIRECTORY / filename).read_text(encoding="utf-8"))


def response_schema_for_stage(stage):
    """Identify the expected response schema for a generation stage."""
    if stage.startswith("classification-batch-"):
        return FragmentClassificationResult

    if stage == "hierarchy-identification":
        return CurriculumHierarchy

    if stage.startswith("unit-inventory-"):
        return InventoryUnit

    if stage.startswith("unit-"):
        return ExpandedUnit

    raise AssertionError(f"Unexpected generation stage: {stage}")


class RecordedResponseProvider:
    """Replay original model responses in their recorded order."""

    def __init__(self, attempts):
        self.attempts = attempts
        self.position = 0

    def generate(self, request):
        assert self.position < len(self.attempts), "Unexpected additional generation call"

        attempt = self.attempts[self.position]
        self.position += 1

        expected_schema = response_schema_for_stage(attempt["stage"])

        assert request.response_schema is expected_schema

        # Replay original outputs, not previously reconciled outputs.
        return GenerationResult(
            output=expected_schema.model_validate(attempt["output"]),
            model=attempt["model"],
            input_tokens=attempt["input_tokens"],
            output_tokens=attempt["output_tokens"],
            elapsed_seconds=attempt["elapsed_seconds"],
            completion_reason=attempt["completion_reason"],
        )


@pytest.mark.parametrize(
    (
        "dataset",
        "expected_fragments",
        "expected_units",
        "expected_topics",
        "expected_concepts",
        "expected_objectives",
        "expected_criteria",
        "expected_calls",
        "expected_retries",
    ),
    [
        ("math7", 176, 8, 46, 88, 88, 229, 22, 1),
        ("bennett", 125, 5, 10, 10, 10, 30, 15, 0),
    ],
)
def test_recorded_curriculum_generation(
    dataset,
    expected_fragments,
    expected_units,
    expected_topics,
    expected_concepts,
    expected_objectives,
    expected_criteria,
    expected_calls,
    expected_retries,
):
    segments = load_fixture(f"{dataset}_input.json")
    attempts = load_fixture(f"{dataset}_attempts.json")

    replay = RecordedResponseProvider(attempts)

    provider = Mock()
    provider.generate.side_effect = replay.generate

    generator = CurriculumGenerator(
        provider=provider,
        settings=CurriculumGenerationSettings(
            max_corrective_retries=2,
        ),
        # inventory_prompt_version="4.0",
    )

    assert generator.inventory_prompt_version == "4.0"
    result = generator.generate(segments)

    units = result.curriculum.units
    topics = [topic for unit in units for topic in unit.topics]
    objectives = [objective for topic in topics for objective in topic.objectives]

    assert len(generator.normalized_fragments) == expected_fragments
    assert len(units) == expected_units
    assert len(topics) == expected_topics
    assert result.source_concept_count == expected_concepts
    assert len(objectives) == expected_objectives
    assert sum(len(objective.success_criteria) for objective in objectives) == expected_criteria

    assert len(result.model_calls) == expected_calls
    assert provider.generate.call_count == len(attempts)
    assert replay.position == len(attempts)

    assert (
        sum(attempt["status"] == "failed" for attempt in generator.diagnostics) == expected_retries
    )

    assert [
        (attempt["stage"], attempt["attempt"], attempt["status"])
        for attempt in generator.diagnostics
    ] == [(attempt["stage"], attempt["attempt"], attempt["status"]) for attempt in attempts]

    expected_fragment_ids = {fragment.fragment_id for fragment in generator.normalized_fragments}

    classified_fragment_ids = [item["fragment_id"] for item in result.fragment_dispositions]

    assert len(classified_fragment_ids) == expected_fragments
    assert set(classified_fragment_ids) == expected_fragment_ids

    assert (
        all(objective.source_segment_ids == ["page-1"] for objective in objectives)
        if dataset == "bennett"
        else True
    )
