"""Transactional deletion of learner-owned assessment data."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.assessment_attempt import AssessmentAttempt
from app.models.assessment_presentation import AssessmentPresentation
from app.models.assistance_event import AssistanceEvent
from app.models.assigned_check import AssignedCheck
from app.models.processed_deletion_event import ProcessedDeletionEvent
from app.schemas.deletion_event import (
    DeletionRequestEvent,
    DeletionRequestType,
)
from app.schemas.events import EventType
from app.services.assessment_presentation import lock_learner
from app.services.outbox import record_event


def process_deletion_request(
    session: Session,
    event: DeletionRequestEvent,
) -> bool:
    """Delete scoped assessment data and record completion atomically."""

    if not session.in_transaction():
        raise RuntimeError("An active transaction is required")

    learner_id = event.data.learner_id
    context_id = event.data.context_id

    learner_deletion = event.event_type == DeletionRequestType.LEARNER

    if learner_deletion != (context_id is None):
        raise ValueError("Invalid deletion request scope")

    lock_learner(session, learner_id)

    existing = session.get(
        ProcessedDeletionEvent,
        event.event_id,
    )

    if existing is not None:
        if (
            existing.learner_id != learner_id
            or existing.context_id != context_id
            or existing.event_type != event.event_type.value
        ):
            raise ValueError("Conflicting deletion event")

        return False

    session.add(
        ProcessedDeletionEvent(
            event_id=event.event_id,
            event_type=event.event_type.value,
            learner_id=learner_id,
            context_id=context_id,
        )
    )

    session.flush()

    checks = delete(AssignedCheck).where(AssignedCheck.learner_id == learner_id)
    if context_id is not None:
        checks = checks.where(AssignedCheck.context_id == context_id)
    session.execute(checks)

    statement = select(AssessmentPresentation.presentation_id).where(
        AssessmentPresentation.learner_id == learner_id
    )

    if context_id is not None:
        statement = statement.where(AssessmentPresentation.context_id == context_id)

    session.execute(delete(AssistanceEvent).where(AssistanceEvent.presentation_id.in_(statement)))

    session.execute(
        delete(AssessmentAttempt).where(AssessmentAttempt.presentation_id.in_(statement))
    )

    session.execute(
        delete(AssessmentPresentation).where(AssessmentPresentation.presentation_id.in_(statement))
    )

    data = {
        "learner_id": learner_id,
        "request_event_id": event.event_id,
    }

    if context_id is None:
        event_type = EventType.LEARNER_DATA_DELETION_COMPLETED
    else:
        event_type = EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED
        data["context_id"] = context_id

    record_event(session, event_type, data)

    return True
