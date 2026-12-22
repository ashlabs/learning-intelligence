"""Durable delivery of verified assessment evidence."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import EvidenceSubmissionSettings
from app.integrations.learner_intelligence import (
    EvidenceSubmissionError,
    LearningInteractionRequest,
    VerifiedSkillOutcome,
    submit_learning_interaction,
)
from app.models.assessment_attempt import (
    AssessmentAttempt,
    EvidenceStatus,
    GradingStatus,
)
from app.models.assessment_item import AssessmentItem
from app.schemas.assessment_attempt import AssessmentAttemptResponse
from app.services.assessment_presentation import (
    PresentationNotFoundError,
    lock_learner,
)

BLOCKING_ERRORS = frozenset(
    {
        "access_denied",
        "scope_not_found",
        "evidence_conflict",
        "invalid_evidence",
    }
)


def synchronize_evidence(
    session: Session,
    attempt: AssessmentAttempt,
    item: AssessmentItem,
    access_token: str,
) -> AssessmentAttemptResponse:
    """Commit grading before attempting external evidence delivery."""

    if (
        attempt.evidence_status != EvidenceStatus.PENDING
        or attempt.evidence_error_code in BLOCKING_ERRORS
    ):
        response = AssessmentAttemptResponse.model_validate(attempt)
        session.commit()
        return response

    if (
        attempt.grading_status != GradingStatus.VERIFIED
        or attempt.is_correct is None
        or attempt.item_id != item.item_id
    ):
        raise ValueError("Inconsistent assessment evidence")

    outcomes = ()

    if item.skill_id is not None:
        outcomes = (
            VerifiedSkillOutcome(
                skill_id=item.skill_id,
                is_correct=attempt.is_correct,
            ),
        )

    request = LearningInteractionRequest(
        assessment_attempt_id=attempt.assessment_attempt_id,
        learner_id=attempt.learner_id,
        context_id=attempt.context_id,
        curriculum_association_id=attempt.curriculum_association_id,
        curriculum_id=item.curriculum_id,
        curriculum_revision=item.curriculum_revision,
        objective_id=item.objective_id,
        item_id=item.item_id,
        activity_type=attempt.activity_type,
        grading_verified=True,
        is_correct=attempt.is_correct,
        assistance_status=attempt.assistance_status,
        occurred_at=attempt.submitted_at,
        skill_outcomes=outcomes,
    )

    # The grading transaction must survive an upstream failure.
    session.commit()

    acknowledgment = None
    failure_code = None

    try:
        acknowledgment = submit_learning_interaction(
            request,
            access_token,
            EvidenceSubmissionSettings(),
        )

    except EvidenceSubmissionError as error:
        failure_code = error.code

    # Reacquire the learner lock and reload persisted state.
    lock_learner(session, request.learner_id)

    stored = session.scalar(
        select(AssessmentAttempt)
        .where(AssessmentAttempt.assessment_attempt_id == request.assessment_attempt_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if stored is None:
        raise PresentationNotFoundError("Assessment attempt not found")

    if stored.evidence_status == EvidenceStatus.PENDING:
        if acknowledgment is not None:
            stored.evidence_status = EvidenceStatus.SUBMITTED
            stored.interaction_id = acknowledgment.interaction_id
            stored.evidence_error_code = None

        elif stored.evidence_error_code not in BLOCKING_ERRORS:
            stored.evidence_error_code = failure_code

    session.flush()

    response = AssessmentAttemptResponse.model_validate(stored)

    session.commit()

    return response
