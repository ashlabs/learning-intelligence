"""Tests for hierarchical curriculum generation."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.core.config import CurriculumGenerationSettings
from app.generation.curriculum import CurriculumGenerator
from app.generation.validation import CurriculumValidationError
from app.llm.provider import GenerationResult
from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_inventory import CurriculumInventory


@pytest.fixture
def segments():
    return [
        {
            "segment_id": "page-1",
            "text": "Number Operations: Add and subtract integers.",
        }
    ]


@pytest.fixture
def inventory_data():
    return {
        "units": [
            {
                "title": "Number Operations",
                "description": "Integer arithmetic.",
                "source_segment_ids": ["page-1"],
                "derivation": "explicit",
                "topics": [
                    {
                        "title": "Integers",
                        "description": "Integer operations.",
                        "source_segment_ids": ["page-1"],
                        "derivation": "inferred",
                        "concepts": [
                            {
                                "text": "Add and subtract integers.",
                                "source_segment_id": "page-1",
                            }
                        ],
                    }
                ],
            }
        ]
    }


@pytest.fixture
def expansion_data():
    return {
        "unit_id": "unit-1",
        "topics": [
            {
                "topic_id": "unit-1-topic-1",
                "objectives": [
                    {
                        "title": "Add and subtract integers",
                        "description": "Perform integer arithmetic.",
                        "source_segment_ids": ["page-1"],
                        "source_concept_ids": ["unit-1-topic-1-concept-1"],
                        "derivation": "explicit",
                        "success_criteria": [
                            "Calculate sums of integers.",
                            "Calculate differences of integers.",
                        ],
                    }
                ],
            }
        ],
    }


def generation_result(output):
    return GenerationResult(
        output=output,
        model="test-model",
        input_tokens=100,
        output_tokens=100,
        elapsed_seconds=0.1,
        completion_reason="stop",
    )


def create_generator(inventory_data, expansion_data):
    provider = Mock()

    provider.generate.side_effect = [
        generation_result(CurriculumInventory.model_validate(inventory_data)),
        generation_result(ExpandedUnit.model_validate(expansion_data)),
    ]

    return CurriculumGenerator(
        provider=provider,
        settings=CurriculumGenerationSettings(max_corrective_retries=0),
        inventory_prompt_version="2.0",
    )


def test_successful_generation(segments, inventory_data, expansion_data):
    generator = create_generator(inventory_data, expansion_data)

    result = generator.generate(segments)

    assert len(result.curriculum.units) == 1
    assert result.source_concept_count == 1
    assert len(result.model_calls) == 2
    assert len(result.expansions) == 1
    assert generator.provider.generate.call_count == 2

    objective = result.curriculum.units[0].topics[0].objectives[0]

    assert objective.title == "Add and subtract integers"
    assert objective.source_segment_ids == ["page-1"]
    assert len(objective.success_criteria) == 2
    assert "source_concept_ids" not in objective.model_dump()


@pytest.mark.parametrize(
    "field,value",
    [
        ("unit_id", "unknown-unit"),
    ],
)
def test_invalid_unit_identifier(segments, inventory_data, expansion_data, field, value):
    expansion_data[field] = value

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments)


def test_missing_topic(segments, inventory_data, expansion_data):
    additional_topic = deepcopy(inventory_data["units"][0]["topics"][0])
    additional_topic["title"] = "Additional topic"

    inventory_data["units"][0]["topics"].append(additional_topic)

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments)


def test_duplicate_topic(segments, inventory_data, expansion_data):
    expansion_data["topics"].append(deepcopy(expansion_data["topics"][0]))

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments)


def test_uncovered_source_concept(segments, inventory_data, expansion_data):
    inventory_data["units"][0]["topics"][0]["concepts"].append(
        {
            "text": "Multiply integers.",
            "source_segment_id": "page-1",
        }
    )

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(
        CurriculumValidationError,
        match="Uncovered source concepts",
    ):
        generator.generate(segments)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_concept_ids", ["unknown-concept"]),
        ("source_segment_ids", ["unknown-page"]),
        (
            "source_concept_ids",
            [
                "unit-1-topic-1-concept-1",
                "unit-1-topic-1-concept-1",
            ],
        ),
        ("success_criteria", [" "]),
    ],
)
def test_invalid_objective(segments, inventory_data, expansion_data, field, value):
    expansion_data["topics"][0]["objectives"][0][field] = value

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments)


def test_invalid_inventory_reference(segments, inventory_data, expansion_data):
    inventory_data["units"][0]["source_segment_ids"] = ["unknown-page"]

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments)

    assert generator.provider.generate.call_count == 1


def test_empty_source(inventory_data, expansion_data):
    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate([])

    generator.provider.generate.assert_not_called()


def test_duplicate_source_identifiers(segments, inventory_data, expansion_data):
    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(CurriculumValidationError):
        generator.generate(segments + segments)

    generator.provider.generate.assert_not_called()


def test_repeated_concept_group(segments, inventory_data, expansion_data):
    topic = inventory_data["units"][0]["topics"][0]

    topic["concepts"].extend(
        [
            {
                "text": "Multiply integers",
                "source_segment_id": "page-1",
            },
            {
                "text": "Divide integers",
                "source_segment_id": "page-1",
            },
        ]
    )

    duplicate_unit = deepcopy(inventory_data["units"][0])
    duplicate_unit["title"] = "Another unit"

    inventory_data["units"].append(duplicate_unit)

    generator = create_generator(inventory_data, expansion_data)

    with pytest.raises(
        CurriculumValidationError,
        match="Repeated source concept group",
    ):
        generator.generate(segments)

    assert generator.provider.generate.call_count == 1


def test_scope_constraints_propagation(segments, inventory_data, expansion_data):
    concept = inventory_data["units"][0]["topics"][0]["concepts"][0]

    concept["scope_constraints"] = ["Positive integers only"]

    generator = create_generator(inventory_data, expansion_data)

    result = generator.generate(segments)

    expansion_request = generator.provider.generate.call_args_list[1].args[0]

    assert "Positive integers only" in expansion_request.user_prompt

    assert result.inventory[0]["topics"][0]["concepts"][0]["scope_constraints"] == [
        "Positive integers only"
    ]
