"""Asynchronous execution of prerequisite generation jobs."""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.generation.prerequisite import PrerequisiteGenerator
from app.generation.validation import CurriculumValidationError
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.services.prerequisite import (
    replace_prerequisites,
    resolve_generated_prerequisites,
)
from app.services.prerequisite_snapshot import (
    PrerequisiteGenerationSnapshot,
    load_prerequisite_snapshot,
)
from app.services.processing_job import ProcessingConflictError
from app.services.structure_processing import (
    lock_job,
    mark_failed,
    validate_generation_state,
)

logger = logging.getLogger(__name__)


class PrerequisiteProcessingResult(StrEnum):
    NO_JOBS = "no_jobs"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def recover_interrupted_prerequisite_generation(
    session: Session,
) -> None:
    """Fail interrupted prerequisite jobs during worker startup."""

    session.execute(
        update(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.operation_type == ProcessingOperation.PREREQUISITE_GENERATION,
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


@dataclass(frozen=True)
class ClaimedPrerequisiteJob:
    """Claimed job and its detached generation input."""

    curriculum_id: UUID
    job_id: UUID
    attempt_number: int
    parameters: dict
    snapshot: PrerequisiteGenerationSnapshot


def claim_next_prerequisite_job(
    session: Session,
) -> ClaimedPrerequisiteJob | PrerequisiteProcessingResult:
    """Claim a pending job and commit its input snapshot boundary."""

    try:
        candidate = session.execute(
            select(
                CurriculumProcessingJob.curriculum_id,
                CurriculumProcessingJob.job_id,
            )
            .where(
                CurriculumProcessingJob.operation_type
                == ProcessingOperation.PREREQUISITE_GENERATION,
                CurriculumProcessingJob.status == ProcessingStatus.PENDING,
            )
            .order_by(
                CurriculumProcessingJob.created_at,
                CurriculumProcessingJob.job_id,
            )
            .limit(1)
        ).first()

        if candidate is None:
            session.rollback()
            return PrerequisiteProcessingResult.NO_JOBS

        curriculum_id, job_id = candidate

        curriculum, job = lock_job(session, curriculum_id, job_id)

        if job is None or job.status != ProcessingStatus.PENDING:
            session.rollback()
            return PrerequisiteProcessingResult.NO_JOBS

        parameters = dict(job.diagnostics)

        job.status = ProcessingStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempt_count += 1
        attempt_number = job.attempt_count

        try:
            validate_generation_state(curriculum, job)

            snapshot = load_prerequisite_snapshot(session, curriculum_id)

        except SQLAlchemyError:
            raise

        except Exception as error:
            logger.exception("Prerequisite snapshot failed: job_id=%s", job_id)

            conflict = isinstance(error, ProcessingConflictError)

            mark_failed(
                job,
                "GENERATION_CONFLICT" if conflict else "PREREQUISITE_GENERATION_FAILED",
                str(error) if conflict else "Prerequisite generation input could not be prepared",
                {
                    **parameters,
                    "error_type": type(error).__name__,
                },
            )

            session.commit()

            return PrerequisiteProcessingResult.FAILED

        session.commit()

        return ClaimedPrerequisiteJob(
            curriculum_id=curriculum_id,
            job_id=job_id,
            attempt_number=attempt_number,
            parameters=parameters,
            snapshot=snapshot,
        )

    except Exception:
        session.rollback()
        raise


def process_next_prerequisite_generation(
    session: Session,
    generator: PrerequisiteGenerator,
) -> PrerequisiteProcessingResult:
    """Generate and atomically publish a prerequisite graph."""

    claimed = claim_next_prerequisite_job(session)

    if isinstance(claimed, PrerequisiteProcessingResult):
        return claimed

    diagnostics = dict(claimed.parameters)
    generator.diagnostics = []

    try:
        # Inference executes outside the database transaction.
        result = generator.generate(claimed.snapshot.generation_input)

        relationships = resolve_generated_prerequisites(
            claimed.snapshot,
            result,
        )

        diagnostics.update(
            {
                "generation_attempts": generator.diagnostics,
                "model_call_count": len(generator.diagnostics),
                "elapsed_seconds": result.elapsed_seconds,
                "objective_identifiers": {
                    identifier: str(objective_id)
                    for identifier, objective_id in (claimed.snapshot.objective_identifiers.items())
                },
                "evidence_references": claimed.snapshot.evidence_references,
            }
        )

        # Reacquire locks before publishing generated results.
        curriculum, job = lock_job(
            session,
            claimed.curriculum_id,
            claimed.job_id,
        )

        if (
            job is None
            or job.status != ProcessingStatus.RUNNING
            or job.attempt_count != claimed.attempt_number
        ):
            session.rollback()
            return PrerequisiteProcessingResult.FAILED

        validate_generation_state(curriculum, job)

        persistence = replace_prerequisites(
            session,
            curriculum,
            relationships,
            overwrite_existing=bool(claimed.parameters.get("overwrite_existing", False)),
        )

        curriculum.draft_revision += 1

        job.diagnostics = {
            **diagnostics,
            **persistence,
            "result_revision": curriculum.draft_revision,
            "dependency_counts": dict(
                Counter(item.dependency_type.value for item in relationships)
            ),
            "provenance_counts": dict(
                Counter(item.provenance_type.value for item in relationships)
            ),
            "redundant_relationships": result.redundant_relationships,
        }

        job.status = ProcessingStatus.SUCCEEDED
        job.completed_at = datetime.now(UTC)

        session.commit()

        logger.info(
            "Prerequisite generation completed: job_id=%s",
            claimed.job_id,
        )

        return PrerequisiteProcessingResult.SUCCEEDED

    except Exception as error:
        session.rollback()

        logger.exception(
            "Prerequisite generation failed: job_id=%s",
            claimed.job_id,
        )

        diagnostics.update(
            {
                "generation_attempts": generator.diagnostics,
                "model_call_count": len(generator.diagnostics),
                "error_type": type(error).__name__,
            }
        )

        if isinstance(error, CurriculumValidationError):
            diagnostics["validation_error"] = str(error)

        try:
            _, job = lock_job(
                session,
                claimed.curriculum_id,
                claimed.job_id,
            )

            if (
                job is not None
                and job.status == ProcessingStatus.RUNNING
                and job.attempt_count == claimed.attempt_number
            ):
                conflict = isinstance(error, ProcessingConflictError)

                mark_failed(
                    job,
                    "GENERATION_CONFLICT" if conflict else "PREREQUISITE_GENERATION_FAILED",
                    str(error) if conflict else "Prerequisite generation could not be completed",
                    diagnostics,
                )

                session.commit()

            else:
                session.rollback()

        except Exception:
            session.rollback()
            raise

        return PrerequisiteProcessingResult.FAILED
