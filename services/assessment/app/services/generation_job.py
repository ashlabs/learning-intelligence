"""Schedule and retrieve authorized generation jobs."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AssessmentGenerationSettings
from app.models.generation_job import GenerationJob, GenerationJobStatus
from app.schemas.question_generation import QuestionGenerationSnapshot
from app.services.question_generation import GenerationScopeError


class GenerationJobNotFoundError(ValueError):
    """Generation job does not exist or is not accessible."""


class GenerationJobConflictError(ValueError):
    """A concurrent generation request could not be resolved."""


def _active_job(
    session: Session,
    account_id: UUID,
    snapshot: QuestionGenerationSnapshot,
) -> GenerationJob | None:
    request = snapshot.request

    return session.scalar(
        select(GenerationJob).where(
            GenerationJob.requested_by_account_id == account_id,
            GenerationJob.curriculum_id == request.curriculum_id,
            GenerationJob.curriculum_revision == request.curriculum_revision,
            GenerationJob.objective_id == request.objective_id,
            GenerationJob.skill_id == request.skill_id,
            GenerationJob.difficulty == request.difficulty,
            GenerationJob.question_type == request.question_type,
            GenerationJob.status.in_(
                [
                    GenerationJobStatus.PENDING,
                    GenerationJobStatus.RUNNING,
                ]
            ),
        )
    )


def schedule_generation_job(
    session: Session,
    account_id: UUID,
    snapshot: QuestionGenerationSnapshot,
    settings: AssessmentGenerationSettings,
) -> GenerationJob:
    """Persist an authorized job without invoking the LLM."""

    request = snapshot.request

    if request.skill_id is None:
        raise GenerationScopeError("Supported canonical skill required")

    existing = _active_job(session, account_id, snapshot)

    if existing is not None:
        return existing

    job_id = uuid4()

    job = GenerationJob(
        job_id=job_id,
        requested_by_account_id=account_id,
        curriculum_id=request.curriculum_id,
        curriculum_revision=request.curriculum_revision,
        objective_id=request.objective_id,
        skill_id=request.skill_id,
        difficulty=request.difficulty,
        question_type=request.question_type,
        input_snapshot=snapshot.model_dump(mode="json"),
        generation_config=settings.model_dump(
            mode="json",
            exclude={"base_url"},
        ),
        max_attempts=1 + settings.max_corrective_retries,
        seed=(settings.seed + job_id.int) % (2**31 - 6),
    )

    try:
        with session.begin_nested():
            session.add(job)
            session.flush()

    except IntegrityError as error:
        constraint = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "uq_generation_jobs_active_scope":
            raise

        existing = _active_job(
            session,
            account_id,
            snapshot,
        )

        if existing is None:
            raise GenerationJobConflictError("Concurrent generation request; retry") from None

        return existing

    return job


def get_owned_generation_job(
    session: Session,
    account_id: UUID,
    job_id: UUID,
) -> GenerationJob:
    """Retrieve an account-owned generation job."""

    job = session.scalar(
        select(GenerationJob).where(
            GenerationJob.job_id == job_id,
            GenerationJob.requested_by_account_id == account_id,
        )
    )

    if job is None:
        raise GenerationJobNotFoundError("Generation job not found")

    return job
