"""Verify recommendation freshness independently of curriculum revision changes."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.canonical_skill import CanonicalSkillStatus
from app.models.curriculum_processing_job import ProcessingStatus
from app.models.learning_objective import MappingResolutionStatus
from app.services.skill_mapping import current_skill_mapping_suggestions


@pytest.fixture
def generated_inputs():
    completed_at = datetime(2026, 1, 1, tzinfo=UTC)
    original_at = completed_at - timedelta(minutes=1)
    unit_id, topic_id, objective_id, other_id, skill_id = (uuid4() for _ in range(5))

    unit = SimpleNamespace(updated_at=original_at)
    topic = SimpleNamespace(unit_id=unit_id, updated_at=original_at)
    objective = SimpleNamespace(
        objective_id=objective_id,
        topic_id=topic_id,
        mapping_resolution_status=MappingResolutionStatus.PENDING,
        mapping_reviewed_at=None,
        updated_at=original_at,
    )
    other = deepcopy(objective)
    other.objective_id = other_id
    skill = SimpleNamespace(
        skill_id=skill_id,
        skill_code="MATH-003",
        status=CanonicalSkillStatus.ACTIVE,
        updated_at=original_at,
    )
    job = SimpleNamespace(
        status=ProcessingStatus.SUCCEEDED,
        completed_at=completed_at,
        diagnostics={
            "skill_identifiers": {"MATH-003": str(skill_id)},
            "suggested_resolutions": {
                str(objective_id): {"status": "mapped", "rationale": "Direct overlap."},
                str(other_id): {"status": "unsupported", "rationale": "Outside catalog."},
            },
        },
    )

    return (
        job,
        {unit_id: unit},
        {topic_id: topic},
        {objective_id: objective, other_id: other},
        {skill_id: skill},
    )


def test_current_suggestions(generated_inputs):
    suggestions = current_skill_mapping_suggestions(*generated_inputs)

    assert {item.status for item in suggestions.values()} == {"mapped", "unsupported"}


def test_reviewed_objective_does_not_invalidate_other_suggestions(generated_inputs):
    job, _, _, objectives, _ = generated_inputs
    reviewed = next(iter(objectives.values()))
    reviewed.mapping_resolution_status = MappingResolutionStatus.MAPPED
    reviewed.mapping_reviewed_at = job.completed_at + timedelta(minutes=1)
    reviewed.updated_at = reviewed.mapping_reviewed_at

    suggestions = current_skill_mapping_suggestions(*generated_inputs)

    assert reviewed.objective_id not in suggestions
    assert len(suggestions) == 1


def test_changed_objective_does_not_invalidate_other_suggestions(generated_inputs):
    job, _, _, objectives, _ = generated_inputs
    changed = next(iter(objectives.values()))
    changed.updated_at = job.completed_at + timedelta(minutes=1)

    suggestions = current_skill_mapping_suggestions(*generated_inputs)

    assert changed.objective_id not in suggestions
    assert len(suggestions) == 1


@pytest.mark.parametrize("entity_index", [1, 2, 4])
def test_changed_context_or_catalog_withholds_suggestions(generated_inputs, entity_index):
    job = generated_inputs[0]
    entity = next(iter(generated_inputs[entity_index].values()))
    entity.updated_at = job.completed_at + timedelta(minutes=1)

    assert current_skill_mapping_suggestions(*generated_inputs) == {}


def test_retired_skill_withholds_suggestions(generated_inputs):
    skill = next(iter(generated_inputs[4].values()))
    skill.status = CanonicalSkillStatus.RETIRED

    assert current_skill_mapping_suggestions(*generated_inputs) == {}


def test_new_skill_withholds_suggestions(generated_inputs):
    skills = generated_inputs[4]
    original = next(iter(skills.values()))
    extra = deepcopy(original)
    extra.skill_id = uuid4()
    extra.skill_code = "MATH-NEW"
    skills[extra.skill_id] = extra

    assert current_skill_mapping_suggestions(*generated_inputs) == {}


def test_invalid_diagnostic_is_not_exposed(generated_inputs):
    job, _, _, objectives, _ = generated_inputs
    changed = next(iter(objectives.values()))
    job.diagnostics["suggested_resolutions"][str(changed.objective_id)] = {
        "status": "mapped",
        "rationale": "",
    }

    suggestions = current_skill_mapping_suggestions(*generated_inputs)

    assert changed.objective_id not in suggestions
    assert len(suggestions) == 1


def test_failed_job_has_no_suggestions(generated_inputs):
    job = generated_inputs[0]
    job.status = ProcessingStatus.FAILED

    assert current_skill_mapping_suggestions(*generated_inputs) == {}
