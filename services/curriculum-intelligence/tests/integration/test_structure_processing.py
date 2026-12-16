"""Integration tests for scheduled structure generation and persistence."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.generation.curriculum import CurriculumGenerationResult
from app.models.canonical_skill import CanonicalSkill
from app.models.curriculum import Curriculum
from app.models.curriculum_processing_job import ProcessingStatus
from app.models.learning_objective import LearningObjective
from app.models.prerequisite import DependencyType, Prerequisite, PrerequisiteProvenanceType
from app.models.skill_mapping import (
    AlignmentType,
    MappingMethod,
    SkillMapping,
)
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas.curriculum import CurriculumCreate
from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_structure import (
    CurriculumStructureUpdate,
    LearningObjectiveContent,
    SourceReference,
    TopicContent,
    UnitContent,
)
from app.schemas.generated_curriculum import GeneratedCurriculum
from app.services.curriculum import CurriculumRevisionError, create_curriculum
from app.services.curriculum_source import upload_source
from app.services.curriculum_structure import (
    StructureValidationError,
    get_curriculum_structure,
    update_curriculum_structure,
)
from app.services.document_processing import process_next_extraction
from app.services.processing_job import (
    ProcessingConflictError,
    schedule_extraction,
    schedule_structure_generation,
)
from app.services.structure_processing import (
    StructureProcessingResult,
    process_next_structure_generation,
    recover_interrupted_generation,
)
from app.storage.documents import LocalDocumentStorage


@pytest.fixture
def draft(database_session, tmp_path):
    session = database_session
    account_id = uuid4()
    curriculum = create_curriculum(
        session, account_id, CurriculumCreate(title="Mathematics", subject="Mathematics")
    )
    storage = LocalDocumentStorage(str(tmp_path))
    source, _ = upload_source(
        session=session,
        storage=storage,
        account_id=account_id,
        curriculum_id=curriculum.curriculum_id,
        expected_revision=0,
        filename="syllabus.txt",
        content=b"Addition of integers",
        max_file_size_bytes=1024,
    )
    schedule_extraction(session, account_id, curriculum.curriculum_id, source.source_id, 1)
    process_next_extraction(session, storage)
    session.refresh(curriculum)
    return account_id, curriculum, source


def generated_result(segment_id):
    content = {
        "title": "Integer addition",
        "description": "Add integers",
        "derivation": "inferred",
        "source_segment_ids": [segment_id],
    }
    objective = {**content, "success_criteria": ["Calculate integer sums"]}
    inventory = [
        {
            **content,
            "unit_id": "unit-1",
            "topics": [
                {
                    **content,
                    "topic_id": "unit-1-topic-1",
                    "concepts": [
                        {
                            "concept_id": "unit-1-topic-1-concept-1",
                            "text": "Addition of integers",
                            "source_segment_id": segment_id,
                        }
                    ],
                }
            ],
        }
    ]
    expansion = ExpandedUnit.model_validate(
        {
            "unit_id": "unit-1",
            "topics": [
                {
                    "topic_id": "unit-1-topic-1",
                    "objectives": [
                        {**objective, "source_concept_ids": ["unit-1-topic-1-concept-1"]}
                    ],
                }
            ],
        }
    )
    curriculum = GeneratedCurriculum.model_validate(
        {"units": [{**content, "topics": [{**content, "objectives": [objective]}]}]}
    )
    return CurriculumGenerationResult(
        curriculum=curriculum,
        inventory=inventory,
        expansions=[expansion],
        model_calls=[],
        elapsed_seconds=0.1,
    )


def fake_generator(session):
    generator = Mock()
    generator.diagnostics = []
    generator.normalized_fragments = []
    generator.inventory_prompt_version = "4.0"

    def generate(segments):
        assert not session.in_transaction()
        return generated_result(segments[0]["segment_id"])

    generator.generate.side_effect = generate
    return generator


def schedule(session, draft, overwrite=False):
    account_id, curriculum, _ = draft
    return schedule_structure_generation(
        session, account_id, curriculum.curriculum_id, curriculum.draft_revision, overwrite
    )


def test_structure_generation(database_session, draft):
    session = database_session
    _, curriculum, source = draft
    original_revision = curriculum.draft_revision
    job = schedule(session, draft)
    assert schedule(session, draft).job_id == job.job_id
    generator = fake_generator(session)
    assert (
        process_next_structure_generation(session, generator) == StructureProcessingResult.SUCCEEDED
    )
    session.refresh(job)
    session.refresh(curriculum)
    assert job.status == ProcessingStatus.SUCCEEDED
    assert curriculum.draft_revision == original_revision + 1
    unit = session.scalar(select(Unit).where(Unit.curriculum_id == curriculum.curriculum_id))
    topic = session.scalar(select(Topic).where(Topic.unit_id == unit.unit_id))
    objective = session.scalar(
        select(LearningObjective).where(LearningObjective.topic_id == topic.topic_id)
    )
    assert objective.success_criteria == ["Calculate integer sums"]
    assert objective.source_references[0]["source_id"] == str(source.source_id)
    assert objective.source_references[0]["start_line"] == 1
    assert job.diagnostics["evidence_index"]["objectives"][str(objective.objective_id)][
        "source_concept_ids"
    ] == ["unit-1-topic-1-concept-1"]
    with pytest.raises(ProcessingConflictError, match="overwrite"):
        schedule(session, draft)
    original_unit_id = unit.unit_id
    replacement = schedule(session, draft, overwrite=True)
    assert (
        process_next_structure_generation(session, generator) == StructureProcessingResult.SUCCEEDED
    )
    session.refresh(replacement)
    assert replacement.status == ProcessingStatus.SUCCEEDED
    units = session.scalars(
        select(Unit).where(Unit.curriculum_id == curriculum.curriculum_id)
    ).all()
    assert len(units) == 1
    assert units[0].unit_id != original_unit_id


def test_stale_job_rejected(database_session, draft):
    session = database_session
    _, curriculum, _ = draft
    job = schedule(session, draft)
    curriculum.draft_revision += 1
    session.commit()
    generator = fake_generator(session)
    assert process_next_structure_generation(session, generator) == StructureProcessingResult.FAILED
    session.refresh(job)
    assert job.error_code == "GENERATION_CONFLICT"
    generator.generate.assert_not_called()


def test_revision_change_during_generation(database_session, draft):
    session = database_session
    _, curriculum, _ = draft
    curriculum_id = curriculum.curriculum_id
    job = schedule(session, draft)
    generator = fake_generator(session)

    def change_revision(segments):
        assert not session.in_transaction()
        changed = session.get(Curriculum, curriculum_id)
        changed.draft_revision += 1
        session.commit()
        return generated_result(segments[0]["segment_id"])

    generator.generate.side_effect = change_revision
    assert process_next_structure_generation(session, generator) == StructureProcessingResult.FAILED
    session.refresh(job)
    assert job.error_code == "GENERATION_CONFLICT"
    assert session.scalar(select(Unit).where(Unit.curriculum_id == curriculum_id)) is None


def test_failed_replacement_preserves_structure(database_session, draft, monkeypatch):
    from app.services import structure_processing

    session = database_session
    _, curriculum, _ = draft
    schedule(session, draft)
    generator = fake_generator(session)
    assert (
        process_next_structure_generation(session, generator) == StructureProcessingResult.SUCCEEDED
    )
    session.refresh(curriculum)
    revision = curriculum.draft_revision
    original_unit = session.scalar(
        select(Unit.unit_id).where(Unit.curriculum_id == curriculum.curriculum_id)
    )
    job = schedule(session, draft, overwrite=True)
    original_replace = structure_processing.replace_structure

    def fail_after_write(*args, **kwargs):
        original_replace(*args, **kwargs)
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(structure_processing, "replace_structure", fail_after_write)
    assert process_next_structure_generation(session, generator) == StructureProcessingResult.FAILED
    session.refresh(job)
    session.refresh(curriculum)
    assert job.status == ProcessingStatus.FAILED
    assert curriculum.draft_revision == revision
    assert (
        session.scalar(select(Unit.unit_id).where(Unit.curriculum_id == curriculum.curriculum_id))
        == original_unit
    )


def test_recover_interrupted_job(database_session, draft):
    session = database_session
    job = schedule(session, draft)
    job.status = ProcessingStatus.RUNNING
    session.commit()
    recover_interrupted_generation(session)
    session.refresh(job)
    assert job.status == ProcessingStatus.FAILED
    assert job.error_code == "GENERATION_INTERRUPTED"
    assert schedule(session, draft).job_id != job.job_id


def test_retrieve_empty_structure(database_session, draft):
    account_id, curriculum, _ = draft

    result = get_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert result.units == []
    assert result.draft_revision == curriculum.draft_revision


@pytest.fixture
def manual_structure(database_session, draft):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=curriculum.draft_revision,
        units=[
            UnitContent(
                title="Integers",
                topics=[
                    TopicContent(
                        title="Addition",
                        objectives=[
                            LearningObjectiveContent(
                                title="Add integers",
                                description="Calculate integer sums",
                                success_criteria=["Add signed integers"],
                            )
                        ],
                    )
                ],
            ),
            UnitContent(
                title="Fractions",
                topics=[
                    TopicContent(
                        title="Multiplication",
                        objectives=[
                            LearningObjectiveContent(
                                title="Multiply fractions",
                                description="Calculate fraction products",
                                success_criteria=["Multiply two fractions"],
                            )
                        ],
                    )
                ],
            ),
        ],
    )

    return update_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
        request,
    )


def test_create_manual_structure(database_session, draft, manual_structure):
    account_id, curriculum, _ = draft

    result = get_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert result == manual_structure
    assert len(result.units) == 2

    for unit in result.units:
        assert unit.unit_id is not None
        assert unit.topics[0].topic_id is not None
        assert unit.topics[0].objectives[0].objective_id is not None


def test_edit_and_reorder_structure(database_session, draft, manual_structure):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    original_unit_id = request.units[0].unit_id
    original_objective_id = request.units[0].topics[0].objectives[0].objective_id

    request.units[0].title = "Signed Integers"
    request.units[0].topics[0].objectives[0].title = "Add signed integers"
    request.units.reverse()

    result = update_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
        request,
    )

    assert result.units[0].title == "Fractions"
    assert result.units[1].title == "Signed Integers"
    assert result.units[1].unit_id == original_unit_id

    objective = result.units[1].topics[0].objectives[0]

    assert objective.objective_id == original_objective_id
    assert objective.title == "Add signed integers"
    assert result.draft_revision == request.expected_revision + 1


def test_move_and_delete_structure(database_session, draft, manual_structure):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    removed_unit_id = request.units[0].unit_id
    moved_topic = request.units[0].topics.pop()

    request.units[1].topics.append(moved_topic)
    request.units.pop(0)

    result = update_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
        request,
    )

    assert len(result.units) == 1
    assert len(result.units[0].topics) == 2
    assert result.units[0].topics[1] == moved_topic

    assert database_session.get(Unit, removed_unit_id) is None


def test_reject_stale_structure_update(database_session, draft, manual_structure):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision - 1,
        units=[],
    )

    with pytest.raises(CurriculumRevisionError):
        update_curriculum_structure(
            database_session,
            account_id,
            curriculum.curriculum_id,
            request,
        )

    assert (
        get_curriculum_structure(database_session, account_id, curriculum.curriculum_id)
        == manual_structure
    )


@pytest.mark.parametrize("invalid_identifier", ["unknown", "duplicate"])
def test_reject_invalid_structure_identifier(
    database_session, draft, manual_structure, invalid_identifier
):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    if invalid_identifier == "unknown":
        request.units[0].unit_id = uuid4()
    else:
        request.units[1].unit_id = request.units[0].unit_id

    with pytest.raises(StructureValidationError):
        update_curriculum_structure(
            database_session,
            account_id,
            curriculum.curriculum_id,
            request,
        )

    assert (
        get_curriculum_structure(database_session, account_id, curriculum.curriculum_id)
        == manual_structure
    )


def test_reject_invalid_source_reference(database_session, draft, manual_structure):
    account_id, curriculum, source = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    request.units[0].source_references.append(
        SourceReference(
            source_id=source.source_id,
            segment_id="nonexistent-segment",
            derivation="manual",
        )
    )

    with pytest.raises(StructureValidationError):
        update_curriculum_structure(
            database_session,
            account_id,
            curriculum.curriculum_id,
            request,
        )

    assert (
        get_curriculum_structure(database_session, account_id, curriculum.curriculum_id)
        == manual_structure
    )


def test_structure_update_rollback(database_session, draft, manual_structure, monkeypatch):
    from app.services import curriculum_structure

    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    request.units[0].title = "Modified unit"

    original_apply = curriculum_structure.apply_structure_changes

    def fail_after_write(*args, **kwargs):
        original_apply(*args, **kwargs)
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        curriculum_structure,
        "apply_structure_changes",
        fail_after_write,
    )

    with pytest.raises(RuntimeError, match="Simulated persistence failure"):
        update_curriculum_structure(
            database_session,
            account_id,
            curriculum.curriculum_id,
            request,
        )

    assert (
        get_curriculum_structure(database_session, account_id, curriculum.curriculum_id)
        == manual_structure
    )


@pytest.fixture(params=["prerequisite", "skill_mapping"])
def dependent_objective(database_session, manual_structure, request):
    first = manual_structure.units[0].topics[0].objectives[0]
    second = manual_structure.units[1].topics[0].objectives[0]

    if request.param == "prerequisite":
        dependency = Prerequisite(
            objective_id=second.objective_id,
            prerequisite_objective_id=first.objective_id,
            dependency_type=DependencyType.RECOMMENDED,
            rationale="Test prerequisite relationship",
            provenance_type=PrerequisiteProvenanceType.INFERRED,
        )
    else:
        skill = CanonicalSkill(
            skill_id=uuid4(),
            skill_code=f"TEST-{uuid4()}",
            name="Integer Addition",
            description="Add signed integers",
            subject="Mathematics",
        )

        database_session.add(skill)
        database_session.flush()

        skill_id = skill.skill_id

        dependency = SkillMapping(
            objective_id=first.objective_id,
            skill_id=skill_id,
            alignment_type=AlignmentType.DIRECT,
            mapping_method=MappingMethod.MANUAL,
            rationale="Test skill mapping relationship",
        )

    database_session.add(dependency)
    database_session.commit()

    return first.objective_id


@pytest.mark.parametrize("operation", ["delete", "modify"])
def test_protect_dependent_objective(
    database_session, draft, manual_structure, dependent_objective, operation
):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    objectives = request.units[0].topics[0].objectives

    assert objectives[0].objective_id == dependent_objective

    if operation == "delete":
        objectives.clear()
    else:
        objectives[0].title = "Changed learning objective"

    with pytest.raises(ProcessingConflictError):
        update_curriculum_structure(
            database_session,
            account_id,
            curriculum.curriculum_id,
            request,
        )

    assert (
        get_curriculum_structure(database_session, account_id, curriculum.curriculum_id)
        == manual_structure
    )


def test_reorder_with_dependencies(database_session, draft, manual_structure, dependent_objective):
    account_id, curriculum, _ = draft

    request = CurriculumStructureUpdate(
        expected_revision=manual_structure.draft_revision,
        units=manual_structure.units,
    ).model_copy(deep=True)

    request.units.reverse()

    result = update_curriculum_structure(
        database_session,
        account_id,
        curriculum.curriculum_id,
        request,
    )

    assert result.units == request.units
    assert result.units[1].topics[0].objectives[0].objective_id == dependent_objective
    assert result.draft_revision == request.expected_revision + 1
