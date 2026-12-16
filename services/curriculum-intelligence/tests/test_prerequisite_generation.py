"""Unit tests for batched prerequisite generation."""

import json

import pytest

from app.core.config import CurriculumGenerationSettings
from app.generation.prerequisite import (
    PrerequisiteGenerator,
    create_prerequisite_batches,
)
from app.generation.prerequisite_validation import PrerequisiteCycleError
from app.generation.validation import CurriculumValidationError
from app.llm.provider import GenerationResult
from app.schemas.prerequisite_generation import (
    PrerequisiteGenerationInput,
    PrerequisiteObjectiveInput,
)


class FakePrerequisiteProvider:
    """Return predetermined structured responses."""

    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def generate(self, request):
        self.requests.append(request)

        output = request.response_schema.model_validate(next(self.responses))

        return GenerationResult(
            output=output,
            model="fake-model",
            input_tokens=100,
            output_tokens=50,
            elapsed_seconds=0.01,
            completion_reason="stop",
        )


@pytest.fixture
def generation_input():
    """Provide four learning objectives for dependency analysis."""

    return PrerequisiteGenerationInput(
        objectives=[
            PrerequisiteObjectiveInput(
                objective_id=f"O{number:03d}",
                unit_title="Mathematics",
                topic_title="Integers",
                title=title,
                description=title,
                success_criteria=["Demonstrate proficiency"],
            )
            for number, title in enumerate(
                [
                    "Add integers",
                    "Subtract integers",
                    "Solve one-step equations",
                    "Solve two-step equations",
                ],
                start=1,
            )
        ],
        target_objective_ids=[
            "O001",
            "O002",
            "O003",
            "O004",
        ],
    )


def make_response(dependencies):
    """Construct structured results from objective dependency pairs."""

    return {
        "results": [
            {
                "objective_id": objective_id,
                "prerequisites": [
                    {
                        "prerequisite_objective_id": prerequisite_id,
                        "dependency_type": "required",
                        "provenance_type": "inferred",
                        "rationale": "Required foundational knowledge.",
                        "source_evidence_ids": [],
                    }
                    for prerequisite_id in prerequisite_ids
                ],
            }
            for objective_id, prerequisite_ids in dependencies.items()
        ]
    }


def test_batch_partitioning(generation_input):
    batches = create_prerequisite_batches(generation_input, batch_size=3)

    assert len(batches) == 2

    assert batches[0].target_objective_ids == ["O001", "O002", "O003"]
    assert batches[1].target_objective_ids == ["O004"]

    for batch in batches:
        assert batch.objectives == generation_input.objectives
        assert batch.source_evidence == generation_input.source_evidence


def test_invalid_batch_size(generation_input):
    with pytest.raises(ValueError, match="Batch size must be positive"):
        create_prerequisite_batches(generation_input, batch_size=0)


def test_successful_batched_generation(generation_input):
    provider = FakePrerequisiteProvider(
        [
            make_response({"O001": [], "O002": []}),
            make_response({"O003": ["O001"], "O004": ["O003"]}),
        ]
    )

    generator = PrerequisiteGenerator(
        provider,
        CurriculumGenerationSettings(
            prerequisite_batch_size=2,
        ),
    )

    result = generator.generate(generation_input)

    assert len(result.results) == 4
    assert result.relationship_count == 2
    assert len(result.model_calls) == 2
    assert len(provider.requests) == 2
    assert len(generator.diagnostics) == 2
    assert result.redundant_relationships == []

    assert [item.objective_id for item in result.results] == generation_input.target_objective_ids

    for request in provider.requests:
        context = json.loads(request.user_prompt.split("Curriculum context:\n", 1)[1])
        assert len(context["objectives"]) == 4

    assert all(diagnostic["status"] == "succeeded" for diagnostic in generator.diagnostics)


def test_batch_corrective_retry(generation_input):
    provider = FakePrerequisiteProvider(
        [
            make_response({"O001": ["O001"], "O002": []}),
            make_response({"O001": [], "O002": []}),
            make_response({"O003": ["O001"], "O004": ["O003"]}),
        ]
    )

    generator = PrerequisiteGenerator(
        provider,
        CurriculumGenerationSettings(
            prerequisite_batch_size=2,
            max_corrective_retries=1,
        ),
    )

    result = generator.generate(generation_input)

    assert result.relationship_count == 2
    assert len(result.model_calls) == 2
    assert len(provider.requests) == 3

    assert [diagnostic["status"] for diagnostic in generator.diagnostics] == [
        "failed",
        "succeeded",
        "succeeded",
    ]

    assert "Self-dependency" in provider.requests[1].user_prompt


def test_batch_retry_exhaustion(generation_input):
    invalid_response = make_response({"O001": ["O001"], "O002": []})

    provider = FakePrerequisiteProvider([invalid_response, invalid_response])

    generator = PrerequisiteGenerator(
        provider,
        CurriculumGenerationSettings(
            prerequisite_batch_size=2,
            max_corrective_retries=1,
        ),
    )

    with pytest.raises(
        CurriculumValidationError,
        match="Self-dependency",
    ):
        generator.generate(generation_input)

    assert len(provider.requests) == 2

    assert all(diagnostic["status"] == "failed" for diagnostic in generator.diagnostics)


def test_cross_batch_cycle_correction(generation_input):
    provider = FakePrerequisiteProvider(
        [
            make_response({"O001": ["O003"], "O002": []}),
            make_response({"O003": ["O001"], "O004": ["O003"]}),
            make_response({"O001": [], "O003": ["O001"]}),
        ]
    )

    generator = PrerequisiteGenerator(
        provider,
        CurriculumGenerationSettings(
            prerequisite_batch_size=2,
            prerequisite_max_graph_retries=1,
        ),
    )

    result = generator.generate(generation_input)

    relationships = {
        item.objective_id: [
            prerequisite.prerequisite_objective_id for prerequisite in item.prerequisites
        ]
        for item in result.results
    }

    assert relationships == {
        "O001": [],
        "O002": [],
        "O003": ["O001"],
        "O004": ["O003"],
    }

    assert len(provider.requests) == 3
    assert len(result.model_calls) == 3
    assert result.relationship_count == 2

    correction_prompt = provider.requests[2].user_prompt

    assert "Cyclic prerequisite dependency" in correction_prompt

    context, _ = json.JSONDecoder().raw_decode(
        correction_prompt.split("Curriculum context:\n", 1)[1]
    )

    assert context["target_objective_ids"] == ["O001", "O003"]

    assert generator.diagnostics[-1]["stage"] == ("prerequisite-graph-correction-1")


@pytest.mark.parametrize("max_graph_retries", [0, 1, 2])
def test_graph_correction_exhaustion(
    generation_input,
    max_graph_retries,
):
    cyclic_response = make_response({"O001": ["O003"], "O003": ["O001"]})

    provider = FakePrerequisiteProvider(
        [
            make_response({"O001": ["O003"], "O002": []}),
            make_response({"O003": ["O001"], "O004": []}),
            *[cyclic_response] * max_graph_retries,
        ]
    )

    generator = PrerequisiteGenerator(
        provider,
        CurriculumGenerationSettings(
            prerequisite_batch_size=2,
            prerequisite_max_graph_retries=max_graph_retries,
        ),
    )

    with pytest.raises(
        PrerequisiteCycleError,
        match="Cyclic prerequisite dependency",
    ):
        generator.generate(generation_input)

    assert len(provider.requests) == 2 + max_graph_retries
