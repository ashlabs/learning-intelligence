"""Unit tests for prerequisite service operations."""

from uuid import uuid4

import pytest

from app.generation.prerequisite import PrerequisiteGenerationResult
from app.generation.validation import CurriculumValidationError
from app.models.prerequisite import (
    DependencyType,
    Prerequisite,
    PrerequisiteProvenanceType,
)
from app.schemas.prerequisite import PrerequisiteContent
from app.schemas.prerequisite_generation import (
    PrerequisiteGenerationInput,
    PrerequisiteGenerationOutput,
)
from app.services.prerequisite import resolve_generated_prerequisites, resolve_reviewed_prerequisite
from app.services.prerequisite_snapshot import PrerequisiteGenerationSnapshot


@pytest.fixture
def content():
    """Provide a reviewed prerequisite with source evidence."""

    source_id = uuid4()

    return PrerequisiteContent(
        objective_id=uuid4(),
        prerequisite_objective_id=uuid4(),
        dependency_type=DependencyType.REQUIRED,
        rationale="Integer arithmetic is required.",
        source_references=[
            {
                "source_id": source_id,
                "segment_id": segment_id,
                "derivation": "explicit",
            }
            for segment_id in ["page-1", "page-2"]
        ],
    )


@pytest.fixture
def existing(content):
    """Provide an existing AI-generated prerequisite."""

    return Prerequisite(
        prerequisite_id=uuid4(),
        objective_id=content.objective_id,
        prerequisite_objective_id=content.prerequisite_objective_id,
        dependency_type=content.dependency_type,
        provenance_type=PrerequisiteProvenanceType.EXPLICIT,
        rationale=content.rationale,
        source_references=[
            reference.model_dump(mode="json", exclude_none=True)
            for reference in content.source_references
        ],
    )


def test_new_relationship_is_manual(content):
    result = resolve_reviewed_prerequisite(content, None)

    assert result.provenance_type == PrerequisiteProvenanceType.MANUAL


@pytest.mark.parametrize(
    "provenance",
    list(PrerequisiteProvenanceType),
)
def test_unchanged_relationship_preserves_provenance(
    content,
    existing,
    provenance,
):
    existing.provenance_type = provenance

    result = resolve_reviewed_prerequisite(content, existing)

    assert result.provenance_type == provenance


def test_reordered_references_preserve_provenance(content, existing):
    content.source_references.reverse()

    result = resolve_reviewed_prerequisite(content, existing)

    assert result.provenance_type == PrerequisiteProvenanceType.EXPLICIT


@pytest.mark.parametrize(
    "changes",
    [
        {"dependency_type": DependencyType.RECOMMENDED},
        {"rationale": "Revised educational justification."},
        {"source_references": []},
    ],
    ids=[
        "dependency-type",
        "rationale",
        "source-evidence",
    ],
)
def test_modified_relationship_becomes_manual(
    content,
    existing,
    changes,
):
    modified = content.model_copy(update=changes)

    result = resolve_reviewed_prerequisite(modified, existing)

    assert result.provenance_type == PrerequisiteProvenanceType.MANUAL

    assert existing.provenance_type == PrerequisiteProvenanceType.EXPLICIT


@pytest.fixture
def generated_data(content):
    reference = content.source_references[0]

    generation_input = PrerequisiteGenerationInput(
        objectives=[
            {
                "objective_id": identifier,
                "unit_title": "Mathematics",
                "topic_title": "Integers",
                "title": title,
                "description": title,
                "success_criteria": ["Demonstrate proficiency"],
            }
            for identifier, title in [
                ("O001", "Integer arithmetic"),
                ("O002", "Integer equations"),
            ]
        ],
        source_evidence=[
            {
                "evidence_id": "E001",
                "text": "Integer arithmetic precedes equation solving.",
            }
        ],
        target_objective_ids=["O001", "O002"],
    )

    snapshot = PrerequisiteGenerationSnapshot(
        generation_input=generation_input,
        objective_identifiers={
            "O001": content.prerequisite_objective_id,
            "O002": content.objective_id,
        },
        evidence_references={
            "E001": reference.model_dump(
                mode="json",
                exclude={"derivation"},
                exclude_none=True,
            )
        },
    )

    output = PrerequisiteGenerationOutput.model_validate(
        {
            "results": [
                {
                    "objective_id": "O001",
                    "prerequisites": [],
                },
                {
                    "objective_id": "O002",
                    "prerequisites": [
                        {
                            "prerequisite_objective_id": "O001",
                            "dependency_type": "required",
                            "provenance_type": "explicit",
                            "rationale": "Integer arithmetic is required.",
                            "source_evidence_ids": ["E001"],
                        }
                    ],
                },
            ]
        }
    )

    result = PrerequisiteGenerationResult(
        results=output.results,
        model_calls=[],
        redundant_relationships=[],
        elapsed_seconds=0.1,
    )

    return snapshot, result


def test_resolve_generated_relationship(generated_data, content):
    snapshot, result = generated_data

    resolved = resolve_generated_prerequisites(snapshot, result)

    assert len(resolved) == 1

    relationship = resolved[0]

    assert relationship.objective_id == content.objective_id
    assert relationship.prerequisite_objective_id == (content.prerequisite_objective_id)

    assert relationship.dependency_type == DependencyType.REQUIRED
    assert relationship.provenance_type == PrerequisiteProvenanceType.EXPLICIT
    assert relationship.source_references == content.source_references[:1]


def test_resolve_empty_graph(generated_data):
    snapshot, result = generated_data

    result.results[1].prerequisites.clear()

    assert resolve_generated_prerequisites(snapshot, result) == []


@pytest.mark.parametrize(
    ("evidence_ids", "expected_error"),
    [
        ([], "Explicit prerequisite lacks source evidence"),
        (["E999"], "Invalid source references"),
    ],
)
def test_reject_invalid_generated_evidence(
    generated_data,
    evidence_ids,
    expected_error,
):
    snapshot, result = generated_data

    result.results[1].prerequisites[0].source_evidence_ids = evidence_ids

    with pytest.raises(
        CurriculumValidationError,
        match=expected_error,
    ):
        resolve_generated_prerequisites(snapshot, result)


def test_reject_incomplete_generated_results(generated_data):
    snapshot, result = generated_data

    result.results.pop()

    with pytest.raises(
        CurriculumValidationError,
        match="Missing, duplicate, or unexpected",
    ):
        resolve_generated_prerequisites(snapshot, result)
