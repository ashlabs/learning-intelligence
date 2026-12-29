"""Integration tests for skill mapping generation and review."""

from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.generation.skill_mapping import SkillMappingGenerationResult
from app.models.canonical_skill import CanonicalSkill, CanonicalSkillStatus
from app.models.curriculum_processing_job import ProcessingStatus
from app.models.learning_objective import LearningObjective, MappingResolutionStatus
from app.models.skill_mapping import MappingMethod, MappingReviewStatus
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas.curriculum import CurriculumCreate
from app.schemas.curriculum_structure import CurriculumStructureUpdate
from app.schemas.skill_mapping import ObjectiveSkillMappingReview, SkillMappingReviewContent
from app.schemas.skill_mapping_generation import SkillMappingGenerationOutput
from app.services import skill_mapping_processing
from app.services.curriculum import create_curriculum
from app.services.curriculum_structure import update_curriculum_structure
from app.services.processing_job import (
    ProcessingConflictError,
    schedule_skill_mapping_generation,
)
from app.services.skill_mapping import (
    get_curriculum_skill_mappings,
    review_objective_skill_mappings,
)
from app.services.skill_mapping_processing import (
    SkillMappingProcessingResult,
    process_next_skill_mapping_generation,
    recover_interrupted_skill_mapping_generation,
)
from scripts.seed_canonical_skills import seed_canonical_skills


@pytest.fixture
def draft(database_session):
    session = database_session
    seed_canonical_skills(session)

    account_id = uuid4()

    curriculum = create_curriculum(
        session,
        account_id,
        CurriculumCreate(
            title="Mathematics",
            subject="Mathematics",
        ),
    )

    update_curriculum_structure(
        session,
        account_id,
        curriculum.curriculum_id,
        CurriculumStructureUpdate(
            expected_revision=0,
            units=[
                {
                    "title": "Mathematics",
                    "topics": [
                        {
                            "title": "Foundations",
                            "objectives": [
                                {
                                    "title": title,
                                    "description": title,
                                    "success_criteria": ["Demonstrate proficiency"],
                                }
                                for title in [
                                    "Add integers",
                                    "Multiply integers",
                                    "Identify geometric figures",
                                ]
                            ],
                        }
                    ],
                }
            ],
        ),
    )

    return account_id, curriculum


def generated_result(generation_input):
    skill_codes = {
        "Add integers": "MATH-003",
        "Multiply integers": "MATH-005",
    }

    results = []

    for objective in generation_input.objectives:
        code = skill_codes.get(objective.title)

        results.append(
            {
                "objective_id": objective.objective_id,
                "suggested_resolution": "mapped" if code else "unsupported",
                "resolution_rationale": "Canonical skill alignment assessment.",
                "mappings": [
                    {
                        "skill_code": code,
                        "alignment_type": "direct",
                        "rationale": "Matching mathematical competency.",
                    }
                ]
                if code
                else [],
            }
        )

    output = SkillMappingGenerationOutput.model_validate({"results": results})

    return SkillMappingGenerationResult(
        results=output.results,
        model_calls=[],
        elapsed_seconds=0.1,
    )


def fake_generator(session):
    generator = Mock()
    generator.diagnostics = []

    def generate(generation_input):
        assert not session.in_transaction()
        return generated_result(generation_input)

    generator.generate.side_effect = generate

    return generator


def schedule(session, draft, overwrite=False):
    account_id, curriculum = draft

    return schedule_skill_mapping_generation(
        session,
        account_id,
        curriculum.curriculum_id,
        curriculum.draft_revision,
        overwrite,
    )


def get_mappings(session, draft):
    account_id, curriculum = draft

    return get_curriculum_skill_mappings(session, account_id, curriculum.curriculum_id)


def test_skill_mapping_generation(database_session, draft):
    session = database_session
    _, curriculum = draft

    revision = curriculum.draft_revision
    job = schedule(session, draft)

    assert schedule(session, draft).job_id == job.job_id

    assert (
        process_next_skill_mapping_generation(session, fake_generator(session))
        == SkillMappingProcessingResult.SUCCEEDED
    )

    session.refresh(job)

    assert job.status == ProcessingStatus.SUCCEEDED
    assert job.diagnostics["mapping_count"] == 2

    assert job.diagnostics["suggested_resolution_counts"] == {
        "mapped": 2,
        "unsupported": 1,
    }

    graph = get_mappings(session, draft)

    assert graph.draft_revision == revision + 1
    assert len(graph.objectives) == 3

    assert all(
        objective.resolution_status == MappingResolutionStatus.PENDING
        for objective in graph.objectives
    )

    mapping = graph.objectives[0].mappings[0]

    assert mapping.skill_code == "MATH-003"
    assert mapping.mapping_method == MappingMethod.AI_PROPOSED
    assert mapping.review_status == MappingReviewStatus.PROPOSED
    assert mapping.reviewed_at is None
    assert graph.objectives[2].mappings == []
    assert [objective.ai_suggestion.status for objective in graph.objectives] == [
        "mapped", "mapped", "unsupported",
    ]


def test_suggestions_survive_other_reviews_and_unrelated_revisions(database_session, draft):
    session = database_session
    account_id, curriculum = draft
    schedule(session, draft)
    assert (
        process_next_skill_mapping_generation(session, fake_generator(session))
        == SkillMappingProcessingResult.SUCCEEDED
    )

    original = get_mappings(session, draft)
    objective = original.objectives[0]
    mapping = objective.mappings[0]

    review_objective_skill_mappings(
        session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=original.draft_revision,
            resolution_status="mapped",
            resolution_rationale="Reviewed the direct alignment.",
            mappings=[
                {
                    "skill_id": mapping.skill_id,
                    "alignment_type": mapping.alignment_type,
                    "rationale": mapping.rationale,
                    "review_status": "approved",
                }
            ],
        ),
    )

    # A curriculum metadata edit changes the revision but not the mapping input.
    curriculum.title = "Renamed mathematics curriculum"
    curriculum.draft_revision += 1
    session.commit()

    updated = get_mappings(session, draft)
    assert updated.objectives[0].ai_suggestion is None
    assert updated.objectives[0].resolution_status == MappingResolutionStatus.MAPPED
    assert updated.objectives[1].ai_suggestion == original.objectives[1].ai_suggestion
    assert updated.objectives[2].ai_suggestion == original.objectives[2].ai_suggestion


@pytest.mark.parametrize("changed_entity", ["objective", "topic", "unit", "catalog"])
def test_suggestions_withheld_for_changed_generation_inputs(database_session, draft, changed_entity):
    session = database_session
    _, curriculum = draft
    job = schedule(session, draft)
    assert (
        process_next_skill_mapping_generation(session, fake_generator(session))
        == SkillMappingProcessingResult.SUCCEEDED
    )

    graph = get_mappings(session, draft)
    objective = session.get(LearningObjective, graph.objectives[2].objective_id)
    topic = session.get(Topic, objective.topic_id)
    unit = session.get(Unit, topic.unit_id)
    changed_at = job.completed_at + timedelta(seconds=1)

    # The fixture keeps an outer transaction open, so explicitly simulate later timestamps.
    session.commit()
    if changed_entity == "objective":
        objective.description = "Changed learning expectation."
        objective.updated_at = changed_at
    elif changed_entity == "topic":
        topic.title = "Changed topic context"
        topic.updated_at = changed_at
    elif changed_entity == "unit":
        unit.title = "Changed unit context"
        unit.updated_at = changed_at
    else:
        skill = session.scalar(
            select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
        )
        skill.description = "Changed canonical skill definition."
        skill.updated_at = changed_at

    curriculum.draft_revision += 1
    session.commit()

    updated = get_mappings(session, draft)
    assert updated.objectives[2].ai_suggestion is None
    if changed_entity == "objective":
        assert updated.objectives[0].ai_suggestion is not None
        assert updated.objectives[1].ai_suggestion is not None
    else:
        assert all(objective.ai_suggestion is None for objective in updated.objectives)


def test_regeneration_preserves_reviewed_objectives(
    database_session,
    draft,
):
    session = database_session
    account_id, curriculum = draft

    schedule(session, draft)

    generator = fake_generator(session)

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.SUCCEEDED
    )

    original = get_mappings(session, draft)
    objective = original.objectives[0]
    mapping = objective.mappings[0]

    reviewed = review_objective_skill_mappings(
        session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=original.draft_revision,
            resolution_status="mapped",
            resolution_rationale="Approved canonical alignment.",
            mappings=[
                {
                    "skill_id": mapping.skill_id,
                    "alignment_type": mapping.alignment_type,
                    "rationale": mapping.rationale,
                    "review_status": "approved",
                }
            ],
        ),
    )

    approved_mapping = reviewed.objectives[0].mappings[0]

    assert approved_mapping.mapping_method == MappingMethod.AI_PROPOSED
    assert approved_mapping.reviewed_by_account_id == account_id
    assert approved_mapping.mapping_id == mapping.mapping_id

    with pytest.raises(ProcessingConflictError, match="overwrite"):
        schedule(session, draft)

    schedule(session, draft, overwrite=True)

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.SUCCEEDED
    )

    updated = get_mappings(session, draft)

    assert updated.objectives[0] == reviewed.objectives[0]

    assert updated.objectives[1].mappings[0].mapping_id == (
        original.objectives[1].mappings[0].mapping_id
    )

    generation_input = generator.generate.call_args.args[0]

    assert [item.title for item in generation_input.objectives] == [
        "Multiply integers",
        "Identify geometric figures",
    ]


def test_stale_skill_mapping_job(database_session, draft):
    session = database_session
    _, curriculum = draft

    job = schedule(session, draft)

    curriculum.draft_revision += 1
    session.commit()

    generator = fake_generator(session)

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.error_code == "GENERATION_CONFLICT"
    generator.generate.assert_not_called()


def test_review_during_generation(database_session, draft):
    session = database_session
    account_id, curriculum = draft

    curriculum_id = curriculum.curriculum_id
    original = get_mappings(session, draft)
    objective_id = original.objectives[0].objective_id

    job = schedule(session, draft)
    generator = fake_generator(session)

    def review_during_inference(generation_input):
        assert not session.in_transaction()

        review_objective_skill_mappings(
            session,
            account_id,
            curriculum_id,
            objective_id,
            ObjectiveSkillMappingReview(
                expected_revision=original.draft_revision,
                resolution_status="unsupported",
                resolution_rationale="Human review during generation.",
                mappings=[],
            ),
        )

        return generated_result(generation_input)

    generator.generate.side_effect = review_during_inference

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.error_code == "GENERATION_CONFLICT"

    updated = get_mappings(session, draft)

    assert updated.objectives[0].resolution_status == (MappingResolutionStatus.UNSUPPORTED)

    assert all(not item.mappings for item in updated.objectives)


def test_catalog_change_during_generation(database_session, draft):
    session = database_session

    job = schedule(session, draft)
    generator = fake_generator(session)

    def retire_skill(generation_input):
        assert not session.in_transaction()

        skill = session.scalar(
            select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
        )

        skill.status = CanonicalSkillStatus.RETIRED
        session.commit()

        return generated_result(generation_input)

    generator.generate.side_effect = retire_skill

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.error_code == "GENERATION_CONFLICT"

    graph = get_mappings(session, draft)

    assert all(not item.mappings for item in graph.objectives)


def test_failed_replacement_preserves_proposals(
    database_session,
    draft,
    monkeypatch,
):
    session = database_session

    schedule(session, draft)
    generator = fake_generator(session)

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.SUCCEEDED
    )

    original = get_mappings(session, draft)
    job = schedule(session, draft, overwrite=True)

    original_replace = skill_mapping_processing.replace_skill_mapping_proposals

    def fail_after_write(*args, **kwargs):
        original_replace(*args, **kwargs)
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        skill_mapping_processing,
        "replace_skill_mapping_proposals",
        fail_after_write,
    )

    def remove_proposals(generation_input):
        result = generated_result(generation_input)

        for objective in result.results:
            objective.mappings.clear()
            objective.suggested_resolution = "unsupported"

        return result

    generator.generate.side_effect = remove_proposals

    assert (
        process_next_skill_mapping_generation(session, generator)
        == SkillMappingProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.status == ProcessingStatus.FAILED
    assert "result_revision" not in job.diagnostics

    assert get_mappings(session, draft) == original


def test_recover_interrupted_skill_mapping_job(database_session, draft):
    session = database_session

    job = schedule(session, draft)
    job.status = ProcessingStatus.RUNNING
    session.commit()

    recover_interrupted_skill_mapping_generation(session)
    session.refresh(job)

    assert job.status == ProcessingStatus.FAILED
    assert job.error_code == "GENERATION_INTERRUPTED"

    assert schedule(session, draft).job_id != job.job_id


def test_manual_skill_mapping_review(database_session, draft):
    account_id, curriculum = draft
    objective = get_mappings(database_session, draft).objectives[0]

    skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-003")
    )

    result = review_objective_skill_mappings(
        database_session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=curriculum.draft_revision,
            resolution_status="mapped",
            resolution_rationale="Direct alignment with integer operations.",
            mappings=[
                SkillMappingReviewContent(
                    skill_id=skill.skill_id,
                    alignment_type="direct",
                    rationale="Matches integer addition.",
                    review_status="approved",
                )
            ],
        ),
    )

    reviewed = result.objectives[0]

    assert reviewed.resolution_status == MappingResolutionStatus.MAPPED
    assert reviewed.reviewed_by_account_id == account_id
    assert reviewed.reviewed_at is not None

    mapping = reviewed.mappings[0]

    assert mapping.mapping_method == MappingMethod.MANUAL
    assert mapping.review_status == MappingReviewStatus.APPROVED
    assert mapping.reviewed_by_account_id == account_id
    assert mapping.reviewed_at is not None


def test_unsupported_objective_review(database_session, draft):
    account_id, curriculum = draft
    objective = get_mappings(database_session, draft).objectives[2]

    result = review_objective_skill_mappings(
        database_session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=curriculum.draft_revision,
            resolution_status="unsupported",
            resolution_rationale="No matching canonical geometry skill.",
            mappings=[],
        ),
    )

    reviewed = result.objectives[2]

    assert reviewed.resolution_status == MappingResolutionStatus.UNSUPPORTED
    assert reviewed.reviewed_by_account_id == account_id
    assert reviewed.reviewed_at is not None
    assert reviewed.mappings == []


def test_reject_ai_proposed_mapping(database_session, draft):
    account_id, curriculum = draft

    schedule(database_session, draft)
    process_next_skill_mapping_generation(database_session, fake_generator(database_session))

    objective = get_mappings(database_session, draft).objectives[0]
    original = objective.mappings[0]

    result = review_objective_skill_mappings(
        database_session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=curriculum.draft_revision,
            resolution_status="unsupported",
            resolution_rationale="Proposed alignment is insufficient.",
            mappings=[
                SkillMappingReviewContent(
                    skill_id=original.skill_id,
                    alignment_type=original.alignment_type,
                    rationale=original.rationale,
                    review_status="rejected",
                )
            ],
        ),
    )

    reviewed = result.objectives[0]
    mapping = reviewed.mappings[0]

    assert reviewed.resolution_status == MappingResolutionStatus.UNSUPPORTED
    assert mapping.mapping_id == original.mapping_id
    assert mapping.mapping_method == MappingMethod.AI_PROPOSED
    assert mapping.review_status == MappingReviewStatus.REJECTED
    assert mapping.reviewed_by_account_id == account_id
    assert mapping.reviewed_at is not None


def test_ambiguous_objective_review(database_session, draft):
    account_id, curriculum = draft

    schedule(database_session, draft)
    process_next_skill_mapping_generation(database_session, fake_generator(database_session))

    objective = get_mappings(database_session, draft).objectives[0]
    original = objective.mappings[0]

    result = review_objective_skill_mappings(
        database_session,
        account_id,
        curriculum.curriculum_id,
        objective.objective_id,
        ObjectiveSkillMappingReview(
            expected_revision=curriculum.draft_revision,
            resolution_status="ambiguous",
            resolution_rationale="Additional curriculum context is needed.",
            mappings=[
                SkillMappingReviewContent(
                    skill_id=original.skill_id,
                    alignment_type=original.alignment_type,
                    rationale=original.rationale,
                    review_status="proposed",
                )
            ],
        ),
    )

    reviewed = result.objectives[0]
    mapping = reviewed.mappings[0]

    assert reviewed.resolution_status == MappingResolutionStatus.AMBIGUOUS
    assert reviewed.reviewed_by_account_id == account_id
    assert reviewed.reviewed_at is not None

    assert mapping.mapping_id == original.mapping_id
    assert mapping.mapping_method == MappingMethod.AI_PROPOSED
    assert mapping.review_status == MappingReviewStatus.PROPOSED
    assert mapping.reviewed_by_account_id is None
    assert mapping.reviewed_at is None
