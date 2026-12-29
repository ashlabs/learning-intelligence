"""Read-only recap of authorized, previously submitted practice responses."""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.assessment_answer_access import AssessmentAnswerAccess
from app.models.assessment_attempt import AssessmentAttempt
from app.models.assessment_item import AssessmentItem, ItemStatus
from app.models.assessment_presentation import (
    ActivityType,
    AssessmentPresentation,
    PresentationStatus,
)
from app.models.assistance_event import AssistanceType
from app.schemas.assessment_history import PracticeHistoryEntry, PracticeHistoryPage
from app.services.assessment_presentation import PresentationUnavailableError
from app.services.item_admission import load_item_candidate
from app.services.lifecycle import scope_has_been_deleted
from app.services.math_question import RenderedQuestion
from app.services.math_tutoring import render_math_assistance


def _solution_steps(
    item: AssessmentItem,
    presentation: AssessmentPresentation,
    *,
    answer_exposed: bool,
) -> tuple[str, ...]:
    # A completed presentation already records answer exposure.
    # Never expose solutions for active presentations or unknown exposure.
    if presentation.status != PresentationStatus.COMPLETED or not answer_exposed:
        return ()

    try:
        content = render_math_assistance(
            load_item_candidate(item),
            (item.verification_metadata or {}).get("classification_skill_code") or "",
            AssistanceType.WORKED_EXPLANATION,
        )
    except ValueError:
        return ()

    return content.steps


def load_practice_history(
    session: Session,
    *,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    account_id: UUID,
    curriculum_id: UUID,
    offset: int,
    limit: int,
) -> PracticeHistoryPage:
    if scope_has_been_deleted(session, learner_id, context_id):
        raise PresentationUnavailableError("Learner or learning context has been deleted")

    rows = session.execute(
        select(
            AssessmentAttempt,
            AssessmentPresentation,
            AssessmentItem,
            AssessmentAnswerAccess.exposed_at,
        )
        .select_from(AssessmentAttempt)
        .join(
            AssessmentPresentation,
            AssessmentPresentation.presentation_id == AssessmentAttempt.presentation_id,
        )
        .join(AssessmentItem, AssessmentItem.item_id == AssessmentPresentation.item_id)
        .outerjoin(
            AssessmentAnswerAccess,
            and_(
                AssessmentAnswerAccess.account_id == account_id,
                AssessmentAnswerAccess.item_id == AssessmentItem.item_id,
            ),
        )
        .where(
            AssessmentPresentation.learner_id == learner_id,
            AssessmentPresentation.context_id == context_id,
            AssessmentPresentation.curriculum_association_id == association_id,
            AssessmentPresentation.requested_by_account_id == account_id,
            AssessmentPresentation.activity_type.in_(
                [ActivityType.PRACTICE, ActivityType.REASSESSMENT, ActivityType.DIAGNOSTIC]
            ),
            AssessmentAttempt.learner_id == learner_id,
            AssessmentAttempt.context_id == context_id,
            AssessmentAttempt.curriculum_association_id == association_id,
            AssessmentAttempt.item_id == AssessmentItem.item_id,
            AssessmentItem.curriculum_id == curriculum_id,
            AssessmentItem.status.in_([ItemStatus.VALIDATED, ItemStatus.RETIRED]),
        )
        .order_by(
            AssessmentAttempt.submitted_at.desc(),
            AssessmentAttempt.assessment_attempt_id.desc(),
        )
        .offset(offset)
        .limit(limit + 1)
    ).all()

    entries = []

    for attempt, presentation, item, exposed_at in rows[:limit]:
        question = RenderedQuestion.model_validate(item.question_content)
        entries.append(
            PracticeHistoryEntry(
                assessment_attempt_id=attempt.assessment_attempt_id,
                activity_type=presentation.activity_type,
                curriculum_revision=item.curriculum_revision,
                objective_id=item.objective_id,
                skill_id=item.skill_id,
                question_content=question,
                submitted_answer=attempt.submitted_answer,
                grading_status=attempt.grading_status,
                is_correct=attempt.is_correct,
                assistance_status=attempt.assistance_status,
                presentation_status=presentation.status,
                submitted_at=attempt.submitted_at,
                solution_steps=_solution_steps(
                    item,
                    presentation,
                    answer_exposed=exposed_at is not None,
                ),
            )
        )

    return PracticeHistoryPage(entries=entries, has_more=len(rows) > limit)
