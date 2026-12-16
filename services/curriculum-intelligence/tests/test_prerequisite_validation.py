"""Unit tests for prerequisite generation validation."""

import pytest

from app.generation.prerequisite_validation import (
    PrerequisiteCycleError,
    find_redundant_prerequisites,
    validate_prerequisite_batch,
    validate_prerequisite_graph,
)
from app.generation.validation import CurriculumValidationError
from app.schemas.prerequisite_generation import (
    GeneratedPrerequisite,
    ObjectivePrerequisiteResult,
    PrerequisiteEvidenceInput,
    PrerequisiteGenerationInput,
    PrerequisiteGenerationOutput,
    PrerequisiteObjectiveInput,
)


@pytest.fixture
def generation_input():
    """Provide three objectives and one source evidence record."""

    return PrerequisiteGenerationInput(
        objectives=[
            PrerequisiteObjectiveInput(
                objective_id=identifier,
                unit_title="Number Systems",
                topic_title="Integers",
                title=title,
                description=title,
                success_criteria=["Demonstrate understanding"],
            )
            for identifier, title in [
                ("O001", "Add integers"),
                ("O002", "Subtract integers"),
                ("O003", "Solve integer equations"),
            ]
        ],
        source_evidence=[
            PrerequisiteEvidenceInput(
                evidence_id="E001",
                text="Integer addition is required before solving equations.",
            )
        ],
        target_objective_ids=["O003"],
    )


def make_prerequisite(**overrides):
    """Construct a candidate prerequisite with optional overrides."""

    attributes = {
        "prerequisite_objective_id": "O001",
        "dependency_type": "required",
        "provenance_type": "inferred",
        "rationale": "Integer addition supports equation solving.",
        "source_evidence_ids": [],
    }

    attributes.update(overrides)

    return GeneratedPrerequisite(**attributes)


def make_output(prerequisites, objective_id="O003"):
    """Construct a batch generation result."""

    return PrerequisiteGenerationOutput(
        results=[
            ObjectivePrerequisiteResult(
                objective_id=objective_id,
                prerequisites=prerequisites,
            )
        ]
    )


@pytest.mark.parametrize(
    "prerequisites",
    [
        [],
        [make_prerequisite()],
        [
            make_prerequisite(),
            make_prerequisite(
                prerequisite_objective_id="O002",
                dependency_type="recommended",
            ),
        ],
        [
            make_prerequisite(
                provenance_type="explicit",
                source_evidence_ids=["E001"],
            )
        ],
    ],
)
def test_valid_prerequisites(generation_input, prerequisites):
    validate_prerequisite_batch(
        generation_input,
        make_output(prerequisites),
    )


@pytest.mark.parametrize(
    ("prerequisites", "expected_error"),
    [
        (
            [make_prerequisite(prerequisite_objective_id="O999")],
            "Unknown prerequisite objective",
        ),
        (
            [make_prerequisite(prerequisite_objective_id="O003")],
            "Self-dependency",
        ),
        (
            [make_prerequisite(), make_prerequisite()],
            "Duplicate prerequisite relationship",
        ),
        (
            [make_prerequisite(source_evidence_ids=["E999"])],
            "Invalid source references",
        ),
        (
            [make_prerequisite(source_evidence_ids=["E001", "E001"])],
            "Duplicate source references",
        ),
        (
            [make_prerequisite(provenance_type="explicit")],
            "Explicit prerequisite lacks source evidence",
        ),
    ],
)
def test_invalid_prerequisites(
    generation_input,
    prerequisites,
    expected_error,
):
    with pytest.raises(CurriculumValidationError, match=expected_error):
        validate_prerequisite_batch(
            generation_input,
            make_output(prerequisites),
        )


def test_unexpected_target_objective(generation_input):
    with pytest.raises(
        CurriculumValidationError,
        match="Missing, duplicate, or unexpected",
    ):
        validate_prerequisite_batch(
            generation_input,
            make_output([], objective_id="O002"),
        )


def test_duplicate_target_results(generation_input):
    output = make_output([])
    output.results.append(output.results[0])

    with pytest.raises(
        CurriculumValidationError,
        match="Missing, duplicate, or unexpected",
    ):
        validate_prerequisite_batch(generation_input, output)


def test_missing_target_result(generation_input):
    generation_input.target_objective_ids.append("O002")

    with pytest.raises(
        CurriculumValidationError,
        match="Missing, duplicate, or unexpected",
    ):
        validate_prerequisite_batch(
            generation_input,
            make_output([]),
        )


@pytest.mark.parametrize(
    "relationships",
    [
        [],
        [("O002", "O001")],
        [("O002", "O001"), ("O003", "O002")],
        [("O003", "O001"), ("O003", "O002")],
        [("O001", "O003")],
    ],
    ids=[
        "independent-objectives",
        "single-dependency",
        "dependency-chain",
        "multiple-prerequisites",
        "reverse-presentation-order",
    ],
)
def test_valid_prerequisite_graph(relationships):
    validate_prerequisite_graph(
        {"O001", "O002", "O003"},
        relationships,
    )


@pytest.mark.parametrize(
    ("relationships", "expected_error"),
    [
        (
            [("O001", "O001")],
            "Self-dependency",
        ),
        (
            [("O999", "O001")],
            "Unknown target objective",
        ),
        (
            [("O001", "O999")],
            "Unknown prerequisite objective",
        ),
        (
            [("O002", "O001"), ("O002", "O001")],
            "Duplicate prerequisite relationship",
        ),
        (
            [("O001", "O002"), ("O002", "O001")],
            "Cyclic prerequisite dependency",
        ),
        (
            [
                ("O001", "O002"),
                ("O002", "O003"),
                ("O003", "O001"),
            ],
            "Cyclic prerequisite dependency",
        ),
    ],
    ids=[
        "self-dependency",
        "unknown-target",
        "unknown-prerequisite",
        "duplicate-relationship",
        "two-objective-cycle",
        "three-objective-cycle",
    ],
)
def test_invalid_prerequisite_graph(
    relationships,
    expected_error,
):
    with pytest.raises(
        CurriculumValidationError,
        match=expected_error,
    ):
        validate_prerequisite_graph(
            {"O001", "O002", "O003"},
            relationships,
        )


@pytest.mark.parametrize(
    ("relationships", "expected"),
    [
        (
            [],
            [],
        ),
        (
            [("O002", "O001")],
            [],
        ),
        (
            [("O002", "O001"), ("O003", "O002")],
            [],
        ),
        (
            [
                ("O002", "O001"),
                ("O003", "O002"),
                ("O003", "O001"),
            ],
            [("O003", "O001")],
        ),
        (
            [
                ("O002", "O001"),
                ("O003", "O001"),
                ("O004", "O002"),
                ("O004", "O003"),
            ],
            [],
        ),
        (
            [
                ("O002", "O001"),
                ("O003", "O002"),
                ("O004", "O003"),
                ("O004", "O001"),
                ("O004", "O002"),
            ],
            [("O004", "O001"), ("O004", "O002")],
        ),
    ],
    ids=[
        "empty-graph",
        "single-dependency",
        "non-redundant-chain",
        "redundant-dependency",
        "diamond-graph",
        "multiple-redundant-dependencies",
    ],
)
def test_find_redundant_prerequisites(
    relationships,
    expected,
):
    validate_prerequisite_graph(
        {"O001", "O002", "O003", "O004"},
        relationships,
    )

    original_relationships = relationships.copy()

    assert find_redundant_prerequisites(relationships) == expected
    assert relationships == original_relationships


def test_cycle_error_exposes_objective_identifiers():
    relationships = [
        ("O001", "O002"),
        ("O002", "O003"),
        ("O003", "O001"),
    ]

    with pytest.raises(PrerequisiteCycleError) as captured:
        validate_prerequisite_graph(
            {"O001", "O002", "O003", "O004"},
            relationships,
        )

    cycle = captured.value.cycle

    assert set(cycle) == {"O001", "O002", "O003"}
    assert cycle[0] == cycle[-1]
