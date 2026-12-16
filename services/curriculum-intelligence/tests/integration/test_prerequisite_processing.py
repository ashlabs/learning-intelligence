"""Integration tests for prerequisite generation and persistence."""

from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.generation.prerequisite import PrerequisiteGenerationResult
from app.generation.validation import CurriculumValidationError
from app.llm.provider import LLMOutputError
from app.models.curriculum import Curriculum
from app.models.curriculum_processing_job import ProcessingStatus
from app.models.prerequisite import DependencyType, PrerequisiteProvenanceType
from app.schemas.curriculum import CurriculumCreate
from app.schemas.curriculum_structure import CurriculumStructureUpdate
from app.schemas.prerequisite import (
    PrerequisiteContent,
    PrerequisiteGraphUpdate,
)
from app.schemas.prerequisite_generation import PrerequisiteGenerationOutput
from app.services import prerequisite_processing
from app.services.curriculum import CurriculumRevisionError, create_curriculum
from app.services.curriculum_source import upload_source
from app.services.curriculum_structure import update_curriculum_structure
from app.services.document_processing import process_next_extraction
from app.services.prerequisite import get_prerequisite_graph, update_prerequisite_graph
from app.services.prerequisite_processing import (
    PrerequisiteProcessingResult,
    process_next_prerequisite_generation,
    recover_interrupted_prerequisite_generation,
)
from app.services.processing_job import (
    ProcessingConflictError,
    schedule_extraction,
    schedule_prerequisite_generation,
    schedule_structure_generation,
)
from app.storage.documents import LocalDocumentStorage


@pytest.fixture
def draft(database_session, tmp_path):
    session = database_session
    account_id = uuid4()

    curriculum = create_curriculum(
        session,
        account_id,
        CurriculumCreate(
            title="Mathematics",
            subject="Mathematics",
        ),
    )

    storage = LocalDocumentStorage(str(tmp_path))

    source, _ = upload_source(
        session=session,
        storage=storage,
        account_id=account_id,
        curriculum_id=curriculum.curriculum_id,
        expected_revision=0,
        filename="syllabus.txt",
        content=b"Integer addition is required before solving equations.",
        max_file_size_bytes=1024,
    )

    schedule_extraction(
        session,
        account_id,
        curriculum.curriculum_id,
        source.source_id,
        1,
    )

    process_next_extraction(session, storage)
    session.refresh(curriculum)

    structure = update_curriculum_structure(
        session,
        account_id,
        curriculum.curriculum_id,
        CurriculumStructureUpdate(
            expected_revision=curriculum.draft_revision,
            units=[
                {
                    "title": "Mathematics",
                    "topics": [
                        {
                            "title": "Integers and equations",
                            "objectives": [
                                {
                                    "title": title,
                                    "description": title,
                                    "success_criteria": ["Demonstrate proficiency"],
                                }
                                for title in [
                                    "Add integers",
                                    "Solve one-step equations",
                                    "Solve two-step equations",
                                ]
                            ],
                        }
                    ],
                }
            ],
        ),
    )

    return account_id, curriculum, source, structure


def generated_result(generation_input):
    evidence_id = generation_input.source_evidence[0].evidence_id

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
                            "rationale": "Integer addition supports equation solving.",
                            "source_evidence_ids": [evidence_id],
                        }
                    ],
                },
                {
                    "objective_id": "O003",
                    "prerequisites": [],
                },
            ]
        }
    )

    return PrerequisiteGenerationResult(
        results=output.results,
        model_calls=[],
        redundant_relationships=[],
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
    account_id, curriculum, _, _ = draft

    return schedule_prerequisite_generation(
        session,
        account_id,
        curriculum.curriculum_id,
        curriculum.draft_revision,
        overwrite,
    )


def test_prerequisite_generation(database_session, draft):
    session = database_session
    account_id, curriculum, source, structure = draft

    original_revision = curriculum.draft_revision

    job = schedule(session, draft)

    assert schedule(session, draft).job_id == job.job_id

    generator = fake_generator(session)

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    session.refresh(job)
    session.refresh(curriculum)

    assert job.status == ProcessingStatus.SUCCEEDED
    assert curriculum.draft_revision == original_revision + 1
    assert job.diagnostics["relationship_count"] == 1

    graph = get_prerequisite_graph(
        session,
        account_id,
        curriculum.curriculum_id,
    )

    assert len(graph.prerequisites) == 1
    assert graph.draft_revision == original_revision + 1

    objectives = structure.units[0].topics[0].objectives
    relationship = graph.prerequisites[0]

    assert relationship.objective_id == objectives[1].objective_id
    assert relationship.prerequisite_objective_id == objectives[0].objective_id
    assert relationship.dependency_type == DependencyType.REQUIRED
    assert relationship.provenance_type == PrerequisiteProvenanceType.EXPLICIT
    assert relationship.source_references[0].source_id == source.source_id
    assert graph.redundant_relationships == []


def test_regeneration_preserves_identifiers(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft

    schedule(session, draft)

    generator = fake_generator(session)

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    original = get_prerequisite_graph(session, account_id, curriculum.curriculum_id)

    original_id = original.prerequisites[0].prerequisite_id

    with pytest.raises(ProcessingConflictError, match="overwrite"):
        schedule(session, draft)

    job = schedule(session, draft, overwrite=True)

    def regenerate(generation_input):
        assert not session.in_transaction()

        result = generated_result(generation_input)

        result.results[1].prerequisites[
            0
        ].rationale = "Signed integer addition is necessary for equation solving."

        return result

    generator.generate.side_effect = regenerate

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    updated = get_prerequisite_graph(session, account_id, curriculum.curriculum_id)

    assert len(updated.prerequisites) == 1
    assert updated.prerequisites[0].prerequisite_id == original_id
    assert updated.prerequisites[0].rationale != original.prerequisites[0].rationale
    assert updated.draft_revision == original.draft_revision + 1

    session.refresh(job)

    assert job.diagnostics["retained_count"] == 1
    assert job.diagnostics["inserted_count"] == 0
    assert job.diagnostics["removed_count"] == 0


def test_conflicting_generation_job(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft

    schedule_structure_generation(
        session,
        account_id,
        curriculum.curriculum_id,
        curriculum.draft_revision,
        overwrite_existing=True,
    )

    with pytest.raises(
        ProcessingConflictError,
        match="Another generation job is already active",
    ):
        schedule(session, draft)


def test_stale_generation_job(database_session, draft):
    session = database_session
    _, curriculum, _, _ = draft

    job = schedule(session, draft)

    curriculum.draft_revision += 1
    session.commit()

    generator = fake_generator(session)

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.error_code == "GENERATION_CONFLICT"
    generator.generate.assert_not_called()


def test_revision_change_during_generation(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft
    curriculum_id = curriculum.curriculum_id

    job = schedule(session, draft)
    generator = fake_generator(session)

    def change_revision(generation_input):
        assert not session.in_transaction()

        changed = session.get(Curriculum, curriculum_id)
        changed.draft_revision += 1
        session.commit()

        return generated_result(generation_input)

    generator.generate.side_effect = change_revision

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.error_code == "GENERATION_CONFLICT"

    graph = get_prerequisite_graph(session, account_id, curriculum_id)

    assert graph.prerequisites == []


def test_failed_replacement_preserves_graph(
    database_session,
    draft,
    monkeypatch,
):
    session = database_session
    account_id, curriculum, _, _ = draft

    schedule(session, draft)
    generator = fake_generator(session)

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    original = get_prerequisite_graph(session, account_id, curriculum.curriculum_id)

    job = schedule(session, draft, overwrite=True)

    original_replace = prerequisite_processing.replace_prerequisites

    def fail_after_write(*args, **kwargs):
        original_replace(*args, **kwargs)
        raise RuntimeError("Simulated persistence failure")

    monkeypatch.setattr(
        prerequisite_processing,
        "replace_prerequisites",
        fail_after_write,
    )

    def regenerate(generation_input):
        result = generated_result(generation_input)

        # Attempt to remove an existing relationship.
        result.results[1].prerequisites.clear()

        return result

    generator.generate.side_effect = regenerate

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.status == ProcessingStatus.FAILED
    assert "result_revision" not in job.diagnostics

    assert get_prerequisite_graph(session, account_id, curriculum.curriculum_id) == original


def test_no_pending_prerequisite_jobs(database_session, draft):
    generator = fake_generator(database_session)

    assert (
        process_next_prerequisite_generation(database_session, generator)
        == PrerequisiteProcessingResult.NO_JOBS
    )

    generator.generate.assert_not_called()


def test_recover_interrupted_prerequisite_job(database_session, draft):
    session = database_session

    job = schedule(session, draft)

    job.status = ProcessingStatus.RUNNING
    session.commit()

    recover_interrupted_prerequisite_generation(session)
    session.refresh(job)

    assert job.status == ProcessingStatus.FAILED
    assert job.error_code == "GENERATION_INTERRUPTED"
    assert job.completed_at is not None

    replacement = schedule(session, draft)

    assert replacement.job_id != job.job_id
    assert replacement.status == ProcessingStatus.PENDING


def test_failed_inference_preserves_graph(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft

    schedule(session, draft)
    generator = fake_generator(session)

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    original = get_prerequisite_graph(session, account_id, curriculum.curriculum_id)

    job = schedule(session, draft, overwrite=True)

    def fail_generation(generation_input):
        assert not session.in_transaction()

        generator.diagnostics.append(
            {
                "stage": "prerequisite-batch-1",
                "attempt": 1,
                "status": "failed",
            }
        )

        raise LLMOutputError("Simulated invalid model output")

    generator.generate.side_effect = fail_generation

    assert (
        process_next_prerequisite_generation(session, generator)
        == PrerequisiteProcessingResult.FAILED
    )

    session.refresh(job)

    assert job.status == ProcessingStatus.FAILED
    assert job.error_code == "PREREQUISITE_GENERATION_FAILED"
    assert job.diagnostics["model_call_count"] == 1
    assert job.diagnostics["error_type"] == "LLMOutputError"
    assert job.diagnostics["generation_attempts"][0]["status"] == "failed"

    assert get_prerequisite_graph(session, account_id, curriculum.curriculum_id) == original


def test_manual_graph_editing(database_session, draft):
    session = database_session
    account_id, curriculum, _, structure = draft
    curriculum_id = curriculum.curriculum_id

    objectives = structure.units[0].topics[0].objectives

    content = PrerequisiteContent(
        objective_id=objectives[1].objective_id,
        prerequisite_objective_id=objectives[0].objective_id,
        dependency_type=DependencyType.REQUIRED,
        rationale="Integer arithmetic supports equation solving.",
    )

    created = update_prerequisite_graph(
        session,
        account_id,
        curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=curriculum.draft_revision,
            prerequisites=[content],
        ),
    )

    assert len(created.prerequisites) == 1
    assert created.prerequisites[0].provenance_type == (PrerequisiteProvenanceType.MANUAL)

    original_id = created.prerequisites[0].prerequisite_id

    content.dependency_type = DependencyType.RECOMMENDED

    updated = update_prerequisite_graph(
        session,
        account_id,
        curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=created.draft_revision,
            prerequisites=[content],
        ),
    )

    assert updated.prerequisites[0].prerequisite_id == original_id
    assert updated.prerequisites[0].dependency_type == DependencyType.RECOMMENDED
    assert updated.draft_revision == created.draft_revision + 1

    removed = update_prerequisite_graph(
        session,
        account_id,
        curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=updated.draft_revision,
            prerequisites=[],
        ),
    )

    assert removed.prerequisites == []
    assert removed.draft_revision == updated.draft_revision + 1

    assert get_prerequisite_graph(session, account_id, curriculum_id) == removed


def test_generated_relationship_provenance_editing(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft
    curriculum_id = curriculum.curriculum_id

    schedule(session, draft)

    assert (
        process_next_prerequisite_generation(session, fake_generator(session))
        == PrerequisiteProcessingResult.SUCCEEDED
    )

    original = get_prerequisite_graph(session, account_id, curriculum_id)

    content = PrerequisiteContent.model_validate(
        original.prerequisites[0].model_dump(exclude={"prerequisite_id", "provenance_type"})
    )

    unchanged = update_prerequisite_graph(
        session,
        account_id,
        curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=original.draft_revision,
            prerequisites=[content],
        ),
    )

    assert unchanged.prerequisites[0].provenance_type == (PrerequisiteProvenanceType.EXPLICIT)

    content.rationale = "Human-reviewed educational justification."

    modified = update_prerequisite_graph(
        session,
        account_id,
        curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=unchanged.draft_revision,
            prerequisites=[content],
        ),
    )

    assert modified.prerequisites[0].provenance_type == (PrerequisiteProvenanceType.MANUAL)

    assert modified.prerequisites[0].prerequisite_id == (original.prerequisites[0].prerequisite_id)


@pytest.mark.parametrize(
    "violation",
    ["self", "duplicate", "cycle", "unknown"],
)
def test_reject_invalid_graph(database_session, draft, violation):
    session = database_session
    account_id, curriculum, _, structure = draft

    objectives = structure.units[0].topics[0].objectives
    first_id = objectives[0].objective_id
    second_id = objectives[1].objective_id

    content = PrerequisiteContent(
        objective_id=second_id,
        prerequisite_objective_id=first_id,
        dependency_type=DependencyType.REQUIRED,
        rationale="Foundational knowledge.",
    )

    original = update_prerequisite_graph(
        session,
        account_id,
        curriculum.curriculum_id,
        PrerequisiteGraphUpdate(
            expected_revision=curriculum.draft_revision,
            prerequisites=[content],
        ),
    )

    relationships = [content]

    if violation == "self":
        relationships.append(content.model_copy(update={"prerequisite_objective_id": second_id}))
    elif violation == "duplicate":
        relationships.append(content.model_copy())
    elif violation == "cycle":
        relationships.append(
            content.model_copy(
                update={
                    "objective_id": first_id,
                    "prerequisite_objective_id": second_id,
                }
            )
        )
    else:
        relationships.append(content.model_copy(update={"prerequisite_objective_id": uuid4()}))

    with pytest.raises(CurriculumValidationError):
        update_prerequisite_graph(
            session,
            account_id,
            curriculum.curriculum_id,
            PrerequisiteGraphUpdate(
                expected_revision=original.draft_revision,
                prerequisites=relationships,
            ),
        )

    assert get_prerequisite_graph(session, account_id, curriculum.curriculum_id) == original


def test_reject_stale_graph_edit(database_session, draft):
    session = database_session
    account_id, curriculum, _, _ = draft

    original = get_prerequisite_graph(session, account_id, curriculum.curriculum_id)

    with pytest.raises(CurriculumRevisionError):
        update_prerequisite_graph(
            session,
            account_id,
            curriculum.curriculum_id,
            PrerequisiteGraphUpdate(
                expected_revision=original.draft_revision - 1,
                prerequisites=[],
            ),
        )

    assert get_prerequisite_graph(session, account_id, curriculum.curriculum_id) == original


def test_reject_cross_curriculum_dependency(database_session, draft):
    session = database_session
    account_id, curriculum, _, structure = draft

    other = create_curriculum(
        session,
        account_id,
        CurriculumCreate(
            title="Other Mathematics",
            subject="Mathematics",
        ),
    )

    other_structure = update_curriculum_structure(
        session,
        account_id,
        other.curriculum_id,
        CurriculumStructureUpdate(
            expected_revision=0,
            units=[
                {
                    "title": "Numbers",
                    "topics": [
                        {
                            "title": "Arithmetic",
                            "objectives": [
                                {
                                    "title": "Add numbers",
                                    "description": "Calculate sums",
                                    "success_criteria": ["Calculate correctly"],
                                }
                            ],
                        }
                    ],
                }
            ],
        ),
    )

    local = structure.units[0].topics[0].objectives[0]
    foreign = other_structure.units[0].topics[0].objectives[0]

    with pytest.raises(
        CurriculumValidationError,
        match="Unknown prerequisite objective",
    ):
        update_prerequisite_graph(
            session,
            account_id,
            curriculum.curriculum_id,
            PrerequisiteGraphUpdate(
                expected_revision=curriculum.draft_revision,
                prerequisites=[
                    PrerequisiteContent(
                        objective_id=local.objective_id,
                        prerequisite_objective_id=foreign.objective_id,
                        dependency_type=DependencyType.REQUIRED,
                        rationale="Cross-curriculum dependency.",
                    )
                ],
            ),
        )


def test_reject_invalid_source_evidence(database_session, draft):
    session = database_session
    account_id, curriculum, source, structure = draft

    objectives = structure.units[0].topics[0].objectives

    content = PrerequisiteContent(
        objective_id=objectives[1].objective_id,
        prerequisite_objective_id=objectives[0].objective_id,
        dependency_type=DependencyType.REQUIRED,
        rationale="Invalid source evidence.",
        source_references=[
            {
                "source_id": source.source_id,
                "segment_id": "nonexistent-segment",
                "derivation": "manual",
            }
        ],
    )

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid prerequisite source reference",
    ):
        update_prerequisite_graph(
            session,
            account_id,
            curriculum.curriculum_id,
            PrerequisiteGraphUpdate(
                expected_revision=curriculum.draft_revision,
                prerequisites=[content],
            ),
        )
