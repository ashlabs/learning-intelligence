"""Ordered assistance delivery and exposure tracking."""

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assessment_attempt import AssistanceStatus
from app.models.assessment_item import AssessmentItem
from app.models.assessment_presentation import (
    ActivityType,
    AssessmentPresentation,
    PresentationStatus,
)
from app.models.assistance_event import AssistanceEvent, AssistanceTrigger
from app.models.tutoring_session import TutoringSession
from app.schemas.assessment_assistance import AssistanceRequest
from app.services.answer_access import (
    has_unexposed_ai_answer,
    record_answer_access,
)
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
from app.services.math_tutoring import (
    ASSISTANCE_STAGES,
    render_math_assistance,
)


def request_assistance(
    session: Session,
    presentation: AssessmentPresentation,
    item: AssessmentItem,
    scope: ResolvedAssessmentScope,
    request: AssistanceRequest,
) -> AssistanceEvent:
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

    if presentation.activity_type == ActivityType.DIAGNOSTIC:
        raise PresentationUnavailableError("Diagnostic questions do not allow assistance")

    existing = session.get(AssistanceEvent, request.assistance_id)

    if existing is not None:
        if existing.presentation_id != presentation.presentation_id:
            raise PresentationUnavailableError("Conflicting assistance identifier")

        return existing

    if presentation.status != PresentationStatus.ACTIVE:
        raise PresentationUnavailableError("Assessment presentation is completed")

    sequence = (
        session.scalar(
            select(func.max(AssistanceEvent.sequence_number)).where(
                AssistanceEvent.presentation_id == presentation.presentation_id
            )
        )
        or 0
    ) + 1

    if sequence > len(ASSISTANCE_STAGES):
        raise PresentationUnavailableError("All assistance stages delivered")

    assistance_type = ASSISTANCE_STAGES[sequence - 1]

    try:
        candidate = load_item_candidate(item)

        content = render_math_assistance(
            candidate,
            scope.classification_skill_code or "",
            assistance_type,
        )

    except ValidationError, ValueError:
        raise PresentationUnavailableError("Verified assistance unavailable") from None

    event = AssistanceEvent(
        assistance_id=request.assistance_id,
        presentation_id=presentation.presentation_id,
        assistance_type=assistance_type,
        triggered_by=AssistanceTrigger.LEARNER,
        sequence_number=sequence,
        content=content.model_dump(mode="json"),
    )

    try:
        with session.begin_nested():
            session.add(event)
            session.flush()
            if content.reveals_solution:
                record_answer_access(
                    session,
                    presentation.requested_by_account_id,
                    (item.item_id,),
                )

    except IntegrityError as error:
        constraint = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "pk_assistance_events":
            raise

        raise PresentationUnavailableError("Conflicting assistance identifier") from None

    return event


def derive_assistance_status(
    session: Session,
    presentation: AssessmentPresentation,
    item: AssessmentItem,
) -> AssistanceStatus:
    """Determine whether the learner previously received relevant assistance."""

    if item.skill_id is None:
        same_problem = AssessmentItem.item_id == item.item_id
    else:
        same_problem = (AssessmentItem.skill_id == item.skill_id) & (
            AssessmentItem.problem_signature == item.problem_signature
        )

    exposed = session.scalar(
        select(AssistanceEvent.assistance_id)
        .join(
            AssessmentPresentation,
            AssessmentPresentation.presentation_id == AssistanceEvent.presentation_id,
        )
        .join(
            AssessmentItem,
            AssessmentItem.item_id == AssessmentPresentation.item_id,
        )
        .where(
            AssessmentPresentation.learner_id == presentation.learner_id,
            same_problem,
        )
        .limit(1)
    )

    if exposed is not None:
        return AssistanceStatus.ASSISTED

    tutored = session.scalar(
        select(TutoringSession.presentation_id)
        .join(
            AssessmentPresentation,
            AssessmentPresentation.presentation_id == TutoringSession.presentation_id,
        )
        .join(
            AssessmentItem,
            AssessmentItem.item_id == AssessmentPresentation.item_id,
        )
        .where(
            AssessmentPresentation.learner_id == presentation.learner_id,
            same_problem,
        )
        .limit(1)
    )

    if tutored is not None:
        return AssistanceStatus.ASSISTED

    if not has_unexposed_ai_answer(
        session,
        item,
        presentation.requested_by_account_id,
    ):
        return AssistanceStatus.UNKNOWN

    previous_presentation = session.scalar(
        select(AssessmentPresentation.presentation_id)
        .join(
            AssessmentItem,
            AssessmentItem.item_id == AssessmentPresentation.item_id,
        )
        .where(
            AssessmentPresentation.learner_id == presentation.learner_id,
            AssessmentPresentation.presentation_id != presentation.presentation_id,
            same_problem,
        )
        .limit(1)
    )

    if previous_presentation is not None:
        return AssistanceStatus.UNKNOWN

    return AssistanceStatus.INDEPENDENT


def get_assistance_history(
    session: Session,
    presentation: AssessmentPresentation,
) -> list[AssistanceEvent]:
    return list(
        session.scalars(
            select(AssistanceEvent)
            .where(AssistanceEvent.presentation_id == presentation.presentation_id)
            .order_by(AssistanceEvent.sequence_number)
        ).all()
    )
