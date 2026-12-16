"""Tests for canonical skill mapping snapshots."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.canonical_skill import CanonicalSkillStatus
from app.models.learning_objective import MappingResolutionStatus
from app.services import skill_mapping_snapshot
from app.services.processing_job import ProcessingConflictError


@pytest.fixture
def snapshot_data(monkeypatch):
    unit_id = uuid4()
    topic_id = uuid4()

    units = {
        unit_id: SimpleNamespace(
            title="Numbers",
            sequence_order=1,
        )
    }

    topics = {
        topic_id: SimpleNamespace(
            title="Integers",
            unit_id=unit_id,
            sequence_order=1,
        )
    }

    objectives = {}

    for order in [3, 1, 2]:
        identifier = uuid4()

        objectives[identifier] = SimpleNamespace(
            objective_id=identifier,
            topic_id=topic_id,
            sequence_order=order,
            title=f"Objective {order}",
            description=f"Description {order}",
            success_criteria=["Demonstrate proficiency"],
            mapping_resolution_status=(
                MappingResolutionStatus.MAPPED if order == 2 else MappingResolutionStatus.PENDING
            ),
        )

    skills = [
        SimpleNamespace(
            skill_id=uuid4(),
            skill_code="MATH-003",
            name="Integer Addition and Subtraction",
            description="Add and subtract integers.",
            subject="Mathematics",
        )
    ]

    monkeypatch.setattr(
        skill_mapping_snapshot,
        "load_structure_entities",
        lambda session, curriculum_id: (units, topics, objectives),
    )

    def list_skills(session, skill_status):
        assert skill_status == CanonicalSkillStatus.ACTIVE
        return skills

    monkeypatch.setattr(
        skill_mapping_snapshot,
        "list_canonical_skills",
        list_skills,
    )

    return SimpleNamespace(
        curriculum_id=uuid4(),
        objectives=objectives,
        skills=skills,
    )


def test_pending_objective_selection(snapshot_data):
    snapshot = skill_mapping_snapshot.load_skill_mapping_snapshot(None, snapshot_data.curriculum_id)

    assert list(snapshot.objective_identifiers) == ["O001", "O003"]

    assert [item.title for item in snapshot.generation_input.objectives] == [
        "Objective 1",
        "Objective 3",
    ]


def test_canonical_skill_identifiers(snapshot_data):
    snapshot = skill_mapping_snapshot.load_skill_mapping_snapshot(None, snapshot_data.curriculum_id)

    assert snapshot.skill_identifiers == {
        "MATH-003": snapshot_data.skills[0].skill_id,
    }


def test_no_pending_objectives(snapshot_data):
    for objective in snapshot_data.objectives.values():
        objective.mapping_resolution_status = MappingResolutionStatus.MAPPED

    with pytest.raises(
        ProcessingConflictError,
        match="no pending learning objectives",
    ):
        skill_mapping_snapshot.load_skill_mapping_snapshot(None, snapshot_data.curriculum_id)


def test_no_active_skills(snapshot_data):
    snapshot_data.skills.clear()

    with pytest.raises(
        ProcessingConflictError,
        match="No active canonical skills",
    ):
        skill_mapping_snapshot.load_skill_mapping_snapshot(None, snapshot_data.curriculum_id)
