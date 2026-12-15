"""Execute structure generation without holding a transaction during inference."""

import logging
from dataclasses import asdict
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.generation.curriculum import CurriculumGenerator
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.services.curriculum_structure import load_generation_sources, replace_structure
from app.services.processing_job import ProcessingConflictError

logger = logging.getLogger(__name__)


class StructureProcessingResult(StrEnum):
    NO_JOBS = "no_jobs"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def recover_interrupted_generation(session: Session) -> None:
    """Fail orphaned running jobs at startup of the single processing worker."""
    session.execute(
        update(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.operation_type == ProcessingOperation.STRUCTURE_GENERATION,
            CurriculumProcessingJob.status == ProcessingStatus.RUNNING,
        )
        .values(
            status=ProcessingStatus.FAILED,
            error_code="GENERATION_INTERRUPTED",
            error_message="Worker stopped before generation completed; submit again",
            completed_at=datetime.now(UTC),
        )
    )
    session.commit()


def lock_job(session, curriculum_id, job_id):
    """Use curriculum-before-job lock order for generation mutations."""
    curriculum = session.get(
        Curriculum, curriculum_id, with_for_update=True, populate_existing=True
    )
    job = session.get(CurriculumProcessingJob, job_id, with_for_update=True, populate_existing=True)
    return curriculum, job


def validate_generation_state(curriculum, job):
    if curriculum is None or curriculum.status != CurriculumStatus.DRAFT:
        raise ProcessingConflictError("Curriculum is no longer a draft")
    if curriculum.draft_revision != job.input_revision:
        raise ProcessingConflictError("Curriculum revision changed")
    if curriculum.approved_at is not None:
        raise ProcessingConflictError("Previously approved curriculum cannot be replaced")


def mark_failed(job, code, message, diagnostics):
    job.status = ProcessingStatus.FAILED
    job.error_code = code
    job.error_message = message
    job.completed_at = datetime.now(UTC)
    job.diagnostics = diagnostics


def process_next_structure_generation(
    session: Session,
    generator: CurriculumGenerator,
) -> StructureProcessingResult:
    """Claim, generate and atomically publish one curriculum draft."""
    try:
        candidate = session.execute(
            select(CurriculumProcessingJob.curriculum_id, CurriculumProcessingJob.job_id)
            .where(
                CurriculumProcessingJob.operation_type == ProcessingOperation.STRUCTURE_GENERATION,
                CurriculumProcessingJob.status == ProcessingStatus.PENDING,
            )
            .order_by(CurriculumProcessingJob.created_at, CurriculumProcessingJob.job_id)
            .limit(1)
        ).first()
        if candidate is None:
            session.rollback()
            return StructureProcessingResult.NO_JOBS

        curriculum_id, job_id = candidate
        curriculum, job = lock_job(session, curriculum_id, job_id)
        if job is None or job.status != ProcessingStatus.PENDING:
            session.rollback()
            return StructureProcessingResult.NO_JOBS

        parameters = dict(job.diagnostics)
        job.status = ProcessingStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempt_count += 1
        attempt_number = job.attempt_count
        try:
            validate_generation_state(curriculum, job)
            segments, references = load_generation_sources(session, curriculum_id)
        except ProcessingConflictError as error:
            mark_failed(job, "GENERATION_CONFLICT", str(error), parameters)
            session.commit()
            return StructureProcessingResult.FAILED

        # The running state and input snapshot are committed before inference.
        session.commit()
    except Exception:
        session.rollback()
        raise

    diagnostics = dict(parameters)
    try:
        result = generator.generate(segments)
        diagnostics.update(
            {
                "inventory_prompt_version": generator.inventory_prompt_version,
                "generation_attempts": generator.diagnostics,
                "normalized_fragments": [
                    asdict(fragment) for fragment in generator.normalized_fragments
                ],
                "fragment_dispositions": result.fragment_dispositions,
                "inventory": result.inventory,
                "expansions": [
                    expansion.model_dump(mode="json") for expansion in result.expansions
                ],
                "source_segment_references": references,
                "elapsed_seconds": result.elapsed_seconds,
            }
        )
        curriculum, job = lock_job(session, curriculum_id, job_id)
        if (
            job is None
            or job.status != ProcessingStatus.RUNNING
            or job.attempt_count != attempt_number
        ):
            session.rollback()
            return StructureProcessingResult.FAILED
        validate_generation_state(curriculum, job)
        diagnostics.update(
            replace_structure(
                session,
                curriculum,
                result,
                references,
                overwrite_existing=bool(parameters.get("overwrite_existing", False)),
            )
        )
        curriculum.draft_revision += 1
        diagnostics["result_revision"] = curriculum.draft_revision
        job.diagnostics = diagnostics
        job.status = ProcessingStatus.SUCCEEDED
        job.completed_at = datetime.now(UTC)
        session.commit()
        logger.info("Structure generation completed: job_id=%s", job_id)
        return StructureProcessingResult.SUCCEEDED
    except Exception as error:
        session.rollback()
        logger.exception("Structure generation failed: job_id=%s", job_id)
        diagnostics["generation_attempts"] = generator.diagnostics
        diagnostics["error_type"] = type(error).__name__
        # An unsuccessful transaction must not advertise persisted identifiers.
        for key in (
            "evidence_index",
            "result_revision",
            "unit_count",
            "topic_count",
            "objective_count",
        ):
            diagnostics.pop(key, None)
        try:
            _, job = lock_job(session, curriculum_id, job_id)
            if (
                job is not None
                and job.status == ProcessingStatus.RUNNING
                and job.attempt_count == attempt_number
            ):
                conflict = isinstance(error, ProcessingConflictError)
                mark_failed(
                    job,
                    "GENERATION_CONFLICT" if conflict else "STRUCTURE_GENERATION_FAILED",
                    str(error)
                    if conflict
                    else "Curriculum structure generation could not be completed",
                    diagnostics,
                )
                session.commit()
            else:
                session.rollback()
        except Exception:
            session.rollback()
            raise
        return StructureProcessingResult.FAILED
