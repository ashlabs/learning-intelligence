"""Idempotent deterministic assessment grading."""

from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assessment_attempt import (
    AssessmentAttempt,
    EvidenceStatus,
    GradingStatus,
)
from app.models.assessment_item import AssessmentItem
from app.models.assessment_presentation import (
    ActivityType,
    AssessmentPresentation,
    PresentationStatus,
)
from app.schemas.assessment_attempt import AssessmentAttemptRequest
from app.services.answer_access import record_answer_access
from app.services.assessment_assistance import derive_assistance_status
from app.services.assessment_presentation import (
    PresentationNotFoundError,
    PresentationUnavailableError,
    build_presentation_response,
    lock_learner,
)
from app.services.item_admission import (
    ResolvedAssessmentScope,
    load_item_candidate,
)
from app.services.math_verification import MathVerificationEngine
from app.services.verification import GradeResult


class AttemptConflictError(PresentationUnavailableError):
    """Attempt identity or presentation state conflict."""


def submit_attempt(
    session: Session,
    presentation: AssessmentPresentation,
    item: AssessmentItem,
    scope: ResolvedAssessmentScope,
    request: AssessmentAttemptRequest,
) -> AssessmentAttempt:
    lock_learner(session, presentation.learner_id)

    presentation = session.scalar(
        select(AssessmentPresentation)
        .where(AssessmentPresentation.presentation_id == presentation.presentation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if presentation is None:
        raise PresentationNotFoundError("Assessment presentation not found")

    build_presentation_response(presentation, item, scope)

    answer = request.answer.model_dump(mode="json")

    existing = session.get(
        AssessmentAttempt,
        request.assessment_attempt_id,
    )

    if existing is not None:
        if (
            existing.presentation_id != presentation.presentation_id
            or existing.submitted_answer != answer
        ):
            raise AttemptConflictError("Conflicting attempt identifier")

        return existing

    if presentation.status != PresentationStatus.ACTIVE:
        raise AttemptConflictError("Assessment presentation is completed")

    try:
        candidate = load_item_candidate(item)

    except ValidationError, ValueError:
        grade = GradeResult(
            "unverifiable",
            None,
            "invalid_candidate",
        )

    else:
        grade = MathVerificationEngine().grade(
            candidate,
            request.answer,
        )

    submitted_at = datetime.now(UTC)

    attempt = AssessmentAttempt(
        assessment_attempt_id=request.assessment_attempt_id,
        presentation_id=presentation.presentation_id,
        item_id=item.item_id,
        learner_id=presentation.learner_id,
        context_id=presentation.context_id,
        curriculum_association_id=presentation.curriculum_association_id,
        activity_type=presentation.activity_type,
        submitted_answer=answer,
        assistance_status=derive_assistance_status(
            session,
            presentation,
            item,
        ),
        grading_status=GradingStatus(grade.status),
        grading_reason=grade.reason,
        is_correct=grade.is_correct,
        evidence_status=(
            EvidenceStatus.PENDING if grade.status == "verified" else EvidenceStatus.NOT_ELIGIBLE
        ),
        started_at=presentation.created_at,
        submitted_at=submitted_at,
    )

    try:
        with session.begin_nested():
            session.add(attempt)

            # A diagnostic observes the first verified response, regardless of correctness.
            if grade.status == "verified" and (
                grade.is_correct is True or presentation.activity_type == ActivityType.DIAGNOSTIC
            ):
                presentation.status = PresentationStatus.COMPLETED
                presentation.completed_at = submitted_at
                record_answer_access(
                    session,
                    presentation.requested_by_account_id,
                    (item.item_id,),
                )

            session.flush()

    except IntegrityError as error:
        constraint = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "pk_assessment_attempts":
            raise

        raise AttemptConflictError("Conflicting attempt identifier") from None

    return attempt
