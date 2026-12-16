"""Asynchronous execution of canonical skill mapping jobs."""

import logging
from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.generation.skill_mapping import SkillMappingGenerator
from app.generation.validation import CurriculumValidationError
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.services.processing_job import ProcessingConflictError
from app.services.skill_mapping import replace_skill_mapping_proposals
from app.services.skill_mapping_snapshot import load_skill_mapping_snapshot
from app.services.structure_processing import (
    lock_job,
    mark_failed,
    validate_generation_state,
)

logger = logging.getLogger(__name__)


class SkillMappingProcessingResult(StrEnum):
    NO_JOBS = "no_jobs"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def recover_interrupted_skill_mapping_generation(
    session: Session,
) -> None:
    """Fail interrupted mapping jobs during worker startup."""

    session.execute(
        update(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.operation_type == ProcessingOperation.SKILL_MAPPING_GENERATION,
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


def process_next_skill_mapping_generation(
    session: Session,
    generator: SkillMappingGenerator,
) -> SkillMappingProcessingResult:
    """Claim, generate and atomically publish skill mapping proposals."""

    try:
        candidate = session.execute(
            select(
                CurriculumProcessingJob.curriculum_id,
                CurriculumProcessingJob.job_id,
            )
            .where(
                CurriculumProcessingJob.operation_type
                == ProcessingOperation.SKILL_MAPPING_GENERATION,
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
            return SkillMappingProcessingResult.NO_JOBS

        curriculum_id, job_id = candidate

        curriculum, job = lock_job(session, curriculum_id, job_id)

        if job is None or job.status != ProcessingStatus.PENDING:
            session.rollback()
            return SkillMappingProcessingResult.NO_JOBS

        parameters = dict(job.diagnostics)

        job.status = ProcessingStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempt_count += 1
        attempt_number = job.attempt_count

        try:
            validate_generation_state(curriculum, job)

            snapshot = load_skill_mapping_snapshot(session, curriculum_id)

        except SQLAlchemyError:
            raise

        except Exception as error:
            logger.exception("Skill mapping snapshot failed: job_id=%s", job_id)

            conflict = isinstance(error, ProcessingConflictError)

            mark_failed(
                job,
                "GENERATION_CONFLICT" if conflict else "SKILL_MAPPING_GENERATION_FAILED",
                str(error) if conflict else "Skill mapping input could not be prepared",
                {
                    **parameters,
                    "error_type": type(error).__name__,
                },
            )

            session.commit()
            return SkillMappingProcessingResult.FAILED

        session.commit()

    except Exception:
        session.rollback()
        raise

    diagnostics = dict(parameters)
    generator.diagnostics = []

    try:
        # No database transaction is held during inference.
        result = generator.generate(snapshot.generation_input)

        diagnostics.update(
            {
                "generation_attempts": generator.diagnostics,
                "model_call_count": len(generator.diagnostics),
                "elapsed_seconds": result.elapsed_seconds,
                "objective_identifiers": {
                    key: str(value) for key, value in snapshot.objective_identifiers.items()
                },
                "skill_identifiers": {
                    key: str(value) for key, value in snapshot.skill_identifiers.items()
                },
            }
        )

        curriculum, job = lock_job(session, curriculum_id, job_id)

        if (
            job is None
            or job.status != ProcessingStatus.RUNNING
            or job.attempt_count != attempt_number
        ):
            session.rollback()
            return SkillMappingProcessingResult.FAILED

        validate_generation_state(curriculum, job)

        persistence = replace_skill_mapping_proposals(
            session,
            curriculum,
            snapshot,
            result,
            overwrite_existing=bool(parameters.get("overwrite_existing", False)),
        )

        curriculum.draft_revision += 1

        job.diagnostics = {
            **diagnostics,
            **persistence,
            "result_revision": curriculum.draft_revision,
            "suggested_resolution_counts": dict(
                Counter(item.suggested_resolution for item in result.results)
            ),
            "alignment_counts": dict(
                Counter(
                    mapping.alignment_type.value
                    for item in result.results
                    for mapping in item.mappings
                )
            ),
            "suggested_resolutions": {
                str(snapshot.objective_identifiers[item.objective_id]): {
                    "status": item.suggested_resolution,
                    "rationale": item.resolution_rationale,
                }
                for item in result.results
            },
        }

        job.status = ProcessingStatus.SUCCEEDED
        job.completed_at = datetime.now(UTC)

        session.commit()

        logger.info("Skill mapping generation completed: job_id=%s", job_id)

        return SkillMappingProcessingResult.SUCCEEDED

    except Exception as error:
        session.rollback()

        logger.exception("Skill mapping generation failed: job_id=%s", job_id)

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
            _, job = lock_job(session, curriculum_id, job_id)

            if (
                job is not None
                and job.status == ProcessingStatus.RUNNING
                and job.attempt_count == attempt_number
            ):
                conflict = isinstance(error, ProcessingConflictError)

                mark_failed(
                    job,
                    "GENERATION_CONFLICT" if conflict else "SKILL_MAPPING_GENERATION_FAILED",
                    str(error) if conflict else "Skill mapping generation could not be completed",
                    diagnostics,
                )

                session.commit()

            else:
                session.rollback()

        except Exception:
            session.rollback()
            raise

        return SkillMappingProcessingResult.FAILED
