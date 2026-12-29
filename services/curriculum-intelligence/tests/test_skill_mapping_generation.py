"""Tests for canonical skill mapping generation."""

import pytest

from app.core.config import CurriculumGenerationSettings
from app.generation.skill_mapping import (
    SkillMappingGenerator,
    create_skill_mapping_batches,
)
from app.generation.skill_mapping_validation import (
    reconcile_skill_mapping_resolutions,
    validate_skill_mapping_batch,
    validate_skill_mapping_input,
)
from app.generation.validation import CurriculumValidationError
from app.llm.provider import GenerationResult
from app.schemas.skill_mapping_generation import (
    SkillMappingGenerationInput,
    SkillMappingGenerationOutput,
)


@pytest.fixture
def generation_input():
    return SkillMappingGenerationInput(
        objectives=[
            {
                "objective_id": identifier,
                "unit_title": "Mathematics",
                "topic_title": "Numbers",
                "title": title,
                "description": title,
                "success_criteria": ["Demonstrate proficiency"],
            }
            for identifier, title in [
                ("O001", "Add and subtract integers"),
                ("O002", "Identify geometric figures"),
            ]
        ],
        canonical_skills=[
            {
                "skill_code": "MATH-003",
                "name": "Addition and Subtraction of Integers",
                "description": "Add and subtract signed integers.",
                "subject": "Mathematics",
            }
        ],
    )


def make_result(
    objective_id="O001",
    resolution="mapped",
    mappings=(("MATH-003", "direct"),),
):
    return {
        "objective_id": objective_id,
        "suggested_resolution": resolution,
        "resolution_rationale": "Educational alignment assessment.",
        "mappings": [
            {
                "skill_code": code,
                "alignment_type": alignment,
                "rationale": "Skill alignment justification.",
            }
            for code, alignment in mappings
        ],
    }


def make_output(first):
    return SkillMappingGenerationOutput.model_validate(
        {
            "results": [
                first,
                make_result("O002", "unsupported", []),
            ]
        }
    )


@pytest.mark.parametrize(
    "resolution,mappings",
    [
        ("mapped", [("MATH-003", "direct")]),
        ("mapped", [("MATH-003", "partial")]),
        ("unsupported", []),
        ("unsupported", [("MATH-003", "supporting")]),
        ("ambiguous", []),
        ("ambiguous", [("MATH-003", "partial")]),
    ],
)
def test_valid_mapping(generation_input, resolution, mappings):
    validate_skill_mapping_batch(
        generation_input,
        make_output(make_result(resolution=resolution, mappings=mappings)),
    )


@pytest.mark.parametrize(
    "resolution,mappings,error",
    [
        ("mapped", [("UNKNOWN", "direct")], "Unknown canonical skill"),
        (
            "mapped",
            [("MATH-003", "direct"), ("MATH-003", "partial")],
            "Duplicate skill mapping",
        ),
        ("mapped", [], "requires direct or partial alignment"),
        (
            "mapped",
            [("MATH-003", "supporting")],
            "requires direct or partial alignment",
        ),
        (
            "unsupported",
            [("MATH-003", "direct")],
            "cannot have direct or partial alignment",
        ),
    ],
)
def test_invalid_mapping(generation_input, resolution, mappings, error):
    with pytest.raises(CurriculumValidationError, match=error):
        validate_skill_mapping_batch(
            generation_input,
            make_output(make_result(resolution=resolution, mappings=mappings)),
        )


@pytest.mark.parametrize(
    "resolution,mappings",
    [
        ("mapped", []),
        ("mapped", [("MATH-003", "supporting")]),
        ("unsupported", [("MATH-003", "direct")]),
        ("unsupported", [("MATH-003", "partial")]),
    ],
)
def test_reconcile_contradictory_resolution(generation_input, resolution, mappings):
    output = make_output(make_result(resolution=resolution, mappings=mappings))
    original = output.model_copy(deep=True)

    reconciled, corrections = reconcile_skill_mapping_resolutions(output)

    assert output == original
    assert reconciled.results[0].suggested_resolution == "ambiguous"
    assert reconciled.results[0].mappings == original.results[0].mappings
    assert "Human review required" in reconciled.results[0].resolution_rationale
    assert reconciled.results[1] == original.results[1]
    assert len(corrections) == 1
    assert corrections[0]["objective_id"] == "O001"
    assert corrections[0]["original_resolution"] == resolution
    assert corrections[0]["corrected_resolution"] == "ambiguous"
    validate_skill_mapping_batch(generation_input, reconciled)


def test_reconcile_preserves_consistent_resolutions(generation_input):
    output = make_output(make_result())
    reconciled, corrections = reconcile_skill_mapping_resolutions(output)

    assert reconciled == output
    assert corrections == []
    validate_skill_mapping_batch(generation_input, reconciled)


def test_reconcile_does_not_bypass_unknown_skill_validation(generation_input):
    output = make_output(make_result(mappings=[("UNKNOWN", "supporting")]))
    reconciled, _ = reconcile_skill_mapping_resolutions(output)

    with pytest.raises(CurriculumValidationError, match="Unknown canonical skill"):
        validate_skill_mapping_batch(generation_input, reconciled)


@pytest.mark.parametrize("violation", ["missing", "duplicate", "unknown"])
def test_objective_coverage(generation_input, violation):
    output = make_output(make_result())

    if violation == "missing":
        output.results.pop()
    elif violation == "duplicate":
        output.results.append(output.results[0])
    else:
        output.results[0].objective_id = "O999"

    with pytest.raises(
        CurriculumValidationError,
        match="Missing, duplicate, or unexpected",
    ):
        validate_skill_mapping_batch(generation_input, output)


@pytest.mark.parametrize("field", ["objectives", "canonical_skills"])
def test_duplicate_input_identifiers(generation_input, field):
    items = getattr(generation_input, field)
    items.append(items[0])

    with pytest.raises(CurriculumValidationError, match="Duplicate"):
        validate_skill_mapping_input(generation_input)


def test_batch_partitioning(generation_input):
    batches = create_skill_mapping_batches(generation_input, 1)

    assert len(batches) == 2

    for batch in batches:
        assert len(batch.objectives) == 1
        assert batch.canonical_skills == generation_input.canonical_skills


def test_invalid_batch_size(generation_input):
    with pytest.raises(ValueError, match="Batch size must be positive"):
        create_skill_mapping_batches(generation_input, 0)


class FakeProvider:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        return GenerationResult(
            output=request.response_schema.model_validate({"results": next(self.responses)}),
            model="fake-model",
            input_tokens=100,
            output_tokens=50,
            elapsed_seconds=0.01,
            completion_reason="stop",
        )


def test_generation_with_corrective_retry(generation_input):
    provider = FakeProvider(
        [
            [make_result(mappings=[("UNKNOWN", "direct")])],
            [make_result()],
            [make_result("O002", "unsupported", [])],
        ]
    )

    generator = SkillMappingGenerator(
        provider,
        CurriculumGenerationSettings(
            skill_mapping_batch_size=1,
            max_corrective_retries=1,
        ),
    )

    result = generator.generate(generation_input)

    assert len(result.results) == 2
    assert result.mapping_count == 1
    assert len(result.model_calls) == 2
    assert len(provider.requests) == 3

    assert [item["status"] for item in generator.diagnostics] == [
        "failed",
        "succeeded",
        "succeeded",
    ]

    assert "Unknown canonical skill" in provider.requests[1].user_prompt


def test_generation_records_reconciled_resolution(generation_input):
    provider = FakeProvider(
        [
            [make_result(mappings=[("MATH-003", "supporting")])],
            [make_result("O002", "unsupported", [])],
        ]
    )
    generator = SkillMappingGenerator(
        provider,
        CurriculumGenerationSettings(
            skill_mapping_batch_size=1,
            max_corrective_retries=0,
        ),
    )

    result = generator.generate(generation_input)

    assert len(provider.requests) == 2
    assert result.results[0].suggested_resolution == "ambiguous"
    assert result.results[0].mappings[0].alignment_type == "supporting"
    assert generator.diagnostics[0]["output"]["results"][0]["suggested_resolution"] == "mapped"
    assert (
        generator.diagnostics[0]["reconciled_output"]["results"][0]["suggested_resolution"]
        == "ambiguous"
    )
    assert generator.diagnostics[0]["reconciliation_corrections"][0]["objective_id"] == "O001"
    assert generator.diagnostics[0]["status"] == "succeeded"


def test_generation_retry_exhaustion(generation_input):
    invalid = [make_result(mappings=[("UNKNOWN", "direct")])]

    provider = FakeProvider([invalid, invalid])

    generator = SkillMappingGenerator(
        provider,
        CurriculumGenerationSettings(
            skill_mapping_batch_size=1,
            max_corrective_retries=1,
        ),
    )

    with pytest.raises(
        CurriculumValidationError,
        match="Unknown canonical skill",
    ):
        generator.generate(generation_input)

    assert len(provider.requests) == 2
