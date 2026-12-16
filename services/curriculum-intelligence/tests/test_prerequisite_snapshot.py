"""Unit tests for prerequisite generation snapshots."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services import prerequisite_snapshot
from app.services.processing_job import ProcessingConflictError


@pytest.fixture
def snapshot_data(monkeypatch):
    """Provide a curriculum hierarchy and hybrid source evidence."""

    curriculum_id = uuid4()
    unit_id = uuid4()
    topic_id = uuid4()
    source_id = uuid4()
    first_id = uuid4()
    second_id = uuid4()

    segment_id = f"{source_id}:page-1"

    reference = {
        "source_id": str(source_id),
        "segment_id": "page-1",
        "page_number": 1,
    }

    units = {
        unit_id: SimpleNamespace(
            title="Number Systems",
            sequence_order=1,
        )
    }

    topics = {
        topic_id: SimpleNamespace(
            unit_id=unit_id,
            title="Integers",
            sequence_order=1,
        )
    }

    objectives = {}

    for identifier, order, title in [
        (second_id, 2, "Subtract integers"),
        (first_id, 1, "Add integers"),
    ]:
        objectives[identifier] = SimpleNamespace(
            objective_id=identifier,
            topic_id=topic_id,
            title=title,
            description=title,
            sequence_order=order,
            success_criteria=["Solve integer problems"],
            source_references=[{**reference, "derivation": "inferred"}],
        )

    segments = [
        {
            "segment_id": segment_id,
            "extraction_method": "hybrid",
            "outside_table_text": "Integer arithmetic",
            "tables": [{"rows": [["Addition", "Subtraction"]]}],
        }
    ]

    monkeypatch.setattr(
        prerequisite_snapshot,
        "load_structure_entities",
        lambda session, curriculum_id: (
            units,
            topics,
            objectives,
        ),
    )

    monkeypatch.setattr(
        prerequisite_snapshot,
        "load_generation_sources",
        lambda session, curriculum_id: (
            segments,
            {segment_id: reference},
        ),
    )

    return SimpleNamespace(
        curriculum_id=curriculum_id,
        objectives=objectives,
        first_id=first_id,
        second_id=second_id,
        reference=reference,
    )


def test_deterministic_objective_identifiers(snapshot_data):
    snapshot = prerequisite_snapshot.load_prerequisite_snapshot(None, snapshot_data.curriculum_id)

    assert snapshot.objective_identifiers == {
        "O001": snapshot_data.first_id,
        "O002": snapshot_data.second_id,
    }

    assert snapshot.generation_input.target_objective_ids == [
        "O001",
        "O002",
    ]


def test_hybrid_source_evidence(snapshot_data):
    snapshot = prerequisite_snapshot.load_prerequisite_snapshot(None, snapshot_data.curriculum_id)

    evidence = snapshot.generation_input.source_evidence

    assert len(evidence) == 1
    assert evidence[0].evidence_id == "E001"
    assert "Integer arithmetic" in evidence[0].text
    assert "Addition" in evidence[0].text
    assert "Subtraction" in evidence[0].text


def test_source_reference_mapping(snapshot_data):
    snapshot = prerequisite_snapshot.load_prerequisite_snapshot(None, snapshot_data.curriculum_id)

    assert snapshot.evidence_references == {
        "E001": snapshot_data.reference,
    }

    for objective in snapshot.generation_input.objectives:
        assert objective.source_evidence_ids == ["E001"]
        assert objective.unit_title == "Number Systems"
        assert objective.topic_title == "Integers"


def test_missing_objectives(snapshot_data):
    snapshot_data.objectives.clear()

    with pytest.raises(
        ProcessingConflictError,
        match="no learning objectives",
    ):
        prerequisite_snapshot.load_prerequisite_snapshot(None, snapshot_data.curriculum_id)


def test_unavailable_source_reference(snapshot_data):
    objective = snapshot_data.objectives[snapshot_data.first_id]

    objective.source_references[0]["segment_id"] = "unknown"

    with pytest.raises(
        ProcessingConflictError,
        match="unavailable source evidence",
    ):
        prerequisite_snapshot.load_prerequisite_snapshot(None, snapshot_data.curriculum_id)
