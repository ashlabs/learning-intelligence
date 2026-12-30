"""Asynchronous generation and independently verified item admission."""

from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AssessmentGenerationSettings
from app.llm.factory import create_llm_provider
from app.llm.provider import LLMOutputError, LLMProvider, LLMProviderError
from app.models.assessment_item import AssessmentItem, ItemOrigin, ItemStatus
from app.models.generation_job import GenerationJob, GenerationJobStatus
from app.schemas.question_generation import QuestionGenerationSnapshot
from app.services.item_admission import create_item_draft, verify_item_draft
from app.services.question_generation import (
    SKILL_POLICIES,
    STANDARD_NUMERIC_PROMPT_VERSION,
    STANDARD_NUMERIC_VARIANTS,
    QuestionGenerator,
    StandardProblemExhaustedError,
    VerifiedStandardTemplate,
)


class GenerationProcessingResult(StrEnum):
    NO_JOBS = "no_jobs"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def _fail(job: GenerationJob, code: str) -> None:
    job.status = GenerationJobStatus.FAILED
    job.error_code = code
    job.completed_at = datetime.now(UTC)


def recover_interrupted_generation_jobs(session: Session) -> None:
    """Fail jobs interrupted by the previous single worker."""

    jobs = session.scalars(
        select(GenerationJob)
        .where(GenerationJob.status == GenerationJobStatus.RUNNING)
        .with_for_update()
    ).all()

    for job in jobs:
        if job.attempt_count and not any(
            diagnostic.get("attempt") == job.attempt_count for diagnostic in job.attempt_diagnostics
        ):
            job.attempt_diagnostics = [
                *job.attempt_diagnostics,
                {
                    "attempt": job.attempt_count,
                    "status": "interrupted",
                },
            ]

        _fail(job, "generation_interrupted")

    session.commit()


def process_next_generation(
    session: Session,
    runtime_settings: AssessmentGenerationSettings,
    provider_factory: Callable[[AssessmentGenerationSettings], LLMProvider] = create_llm_provider,
) -> GenerationProcessingResult:
    """Claim and process one bounded question generation job."""

    job = session.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == GenerationJobStatus.PENDING)
        .order_by(
            GenerationJob.created_at,
            GenerationJob.job_id,
        )
        .limit(1)
        .with_for_update(skip_locked=True)
    )

    if job is None:
        session.rollback()
        return GenerationProcessingResult.NO_JOBS

    job.status = GenerationJobStatus.RUNNING
    job.started_at = datetime.now(UTC)

    job_id = job.job_id
    account_id = job.requested_by_account_id
    max_attempts = job.max_attempts
    seed = job.seed

    try:
        snapshot = QuestionGenerationSnapshot.model_validate(job.input_snapshot)

        settings = AssessmentGenerationSettings(
            **job.generation_config,
            base_url=runtime_settings.base_url,
        )

        request = snapshot.request

        if (
            request.curriculum_id != job.curriculum_id
            or request.curriculum_revision != job.curriculum_revision
            or request.objective_id != job.objective_id
            or request.skill_id != job.skill_id
            or request.difficulty != job.difficulty
            or request.question_type != job.question_type
            or snapshot.skill_code not in SKILL_POLICIES
            or max_attempts != 1 + settings.max_corrective_retries
        ):
            raise ValueError("Inconsistent job snapshot")

    except ValueError, TypeError:
        _fail(job, "invalid_generation_snapshot")
        session.commit()
        return GenerationProcessingResult.FAILED

    # Give the model a small, authorized inventory of existing problem
    # specifications (not stored answers) to reduce duplicate generation.
    avoid_problems = list(
        session.scalars(
            select(AssessmentItem.verification_specification)
            .where(
                AssessmentItem.curriculum_id == request.curriculum_id,
                AssessmentItem.curriculum_revision == request.curriculum_revision,
                AssessmentItem.objective_id == request.objective_id,
                AssessmentItem.status.in_([ItemStatus.VALIDATED, ItemStatus.RETIRED]),
            )
            .order_by(AssessmentItem.created_at.desc(), AssessmentItem.item_id.desc())
            .limit(16)
        ).all()
    )

    # Keep the prompt inventory small, but compare constrained numeric problems
    # against every existing validated or retired signature in the same scope.
    existing_problem_signatures = frozenset()
    verified_templates: list[VerifiedStandardTemplate] = []
    if (
        request.question_type.value == "numeric"
        and request.difficulty.value == "standard"
        and snapshot.skill_code in STANDARD_NUMERIC_VARIANTS
    ):
        existing_problem_signatures = frozenset(
            signature
            for signature in session.scalars(
                select(AssessmentItem.problem_signature).where(
                    AssessmentItem.curriculum_id == request.curriculum_id,
                    AssessmentItem.curriculum_revision == request.curriculum_revision,
                    AssessmentItem.objective_id == request.objective_id,
                    AssessmentItem.status.in_([ItemStatus.VALIDATED, ItemStatus.RETIRED]),
                    AssessmentItem.problem_signature.is_not(None),
                )
            ).all()
            if signature is not None
        )

        # Reuse only a model-selected form already independently verified
        # for the identical revision, objective, skill and response format.
        # Retired items and fallback-generated items cannot seed this list.
        template_rows = session.execute(
            select(AssessmentItem.item_id, AssessmentItem.generation_metadata)
            .where(
                AssessmentItem.curriculum_id == request.curriculum_id,
                AssessmentItem.curriculum_revision == request.curriculum_revision,
                AssessmentItem.objective_id == request.objective_id,
                AssessmentItem.skill_id == request.skill_id,
                AssessmentItem.difficulty == request.difficulty,
                AssessmentItem.question_type == request.question_type,
                AssessmentItem.origin == ItemOrigin.AI_GENERATED,
                AssessmentItem.status == ItemStatus.VALIDATED,
                AssessmentItem.generation_metadata["generation_strategy"].as_string()
                == "constrained_standard_numeric",
                AssessmentItem.generation_metadata["prompt_version"].as_string()
                == STANDARD_NUMERIC_PROMPT_VERSION,
            )
            .order_by(AssessmentItem.created_at.desc(), AssessmentItem.item_id.desc())
            .limit(32)
        )
        seen_variants = set()
        for item_id, metadata in template_rows:
            variant = (metadata or {}).get("template_variant")
            if type(variant) is int and 1 <= variant <= 4 and variant not in seen_variants:
                verified_templates.append(VerifiedStandardTemplate(item_id, variant))
                seen_variants.add(variant)

    # No transaction or database lock remains open during inference.
    session.commit()

    generator = QuestionGenerator(
        provider=provider_factory(settings),
        settings=settings,
    )

    previous_rejection = None

    for attempt in range(1, max_attempts + 1):
        job = session.get(
            GenerationJob,
            job_id,
            with_for_update=True,
            populate_existing=True,
        )

        if (
            job is None
            or job.status != GenerationJobStatus.RUNNING
            or job.attempt_count != attempt - 1
        ):
            session.rollback()
            return GenerationProcessingResult.FAILED

        job.attempt_count = attempt
        session.commit()

        candidate = None
        fatal = False
        reason = None
        output_detail: str | None = None

        try:
            candidate = generator.propose(
                snapshot,
                attempt=attempt,
                previous_rejection=previous_rejection,
                seed=seed,
                avoid_problems=tuple(avoid_problems),
                existing_problem_signatures=existing_problem_signatures,
                verified_templates=tuple(verified_templates),
            )

        except StandardProblemExhaustedError as error:
            reason = "standard_problem_form_exhausted"
            output_detail = str(error)[:512]

        except LLMOutputError as error:
            reason = "invalid_model_output"
            output_detail = str(error)[:512]

        except LLMProviderError:
            reason = "provider_unavailable"
            fatal = True

        job = session.get(
            GenerationJob,
            job_id,
            with_for_update=True,
            populate_existing=True,
        )

        if job is None or job.status != GenerationJobStatus.RUNNING or job.attempt_count != attempt:
            session.rollback()
            return GenerationProcessingResult.FAILED

        diagnostic = {"attempt": attempt}

        if output_detail is not None:
            diagnostic["detail"] = output_detail

        if candidate is not None:
            scope = snapshot.resolved_scope()

            item = create_item_draft(
                session,
                candidate.draft,
                scope,
                origin=ItemOrigin.AI_GENERATED,
                account_id=account_id,
                generation_metadata={
                    **candidate.metadata,
                    "job_id": str(job_id),
                },
            )

            item = verify_item_draft(
                session,
                item.item_id,
                scope,
            )

            diagnostic.update(
                {
                    "item_id": str(item.item_id),
                    "status": item.status.value,
                    "reason": item.verification_metadata["reason"],
                    "generation": candidate.metadata,
                }
            )

            job.attempt_diagnostics = [
                *job.attempt_diagnostics,
                diagnostic,
            ]

            if item.status == ItemStatus.VALIDATED:
                job.status = GenerationJobStatus.SUCCEEDED
                job.result_item_id = item.item_id
                job.completed_at = datetime.now(UTC)

                # Store the validated item and successful job atomically.
                session.commit()

                return GenerationProcessingResult.SUCCEEDED

            reason = item.verification_metadata["reason"]

        else:
            diagnostic.update(
                {
                    "status": "failed",
                    "reason": reason,
                }
            )

            job.attempt_diagnostics = [
                *job.attempt_diagnostics,
                diagnostic,
            ]

        if fatal or attempt == max_attempts:
            _fail(
                job,
                reason if fatal else "attempts_exhausted",
            )

            session.commit()

            return GenerationProcessingResult.FAILED

        previous_rejection = reason

        if candidate is not None:
            problem = candidate.draft.candidate.problem.model_dump(mode="json")
            if problem not in avoid_problems:
                avoid_problems.append(problem)

        if candidate is not None and reason == "difficulty_mismatch":
            classified = item.verification_metadata.get("classified_difficulty")

            previous_rejection = (
                f"difficulty_mismatch: previous candidate classified as "
                f"{classified}; requested "
                f"{snapshot.request.difficulty.value}. "
                "Generate a different problem satisfying the requested policy."
            )

        # Persist rejected candidates before another inference call.
        session.commit()

    raise RuntimeError("Generation attempt loop terminated unexpectedly")
