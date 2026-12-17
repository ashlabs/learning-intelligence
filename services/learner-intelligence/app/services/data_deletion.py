"""Transactional learner and learning context data deletion."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import LearningInteraction
from app.models.processed_deletion_event import ProcessedDeletionEvent
from app.models.skill_evidence import SkillEvidence
from app.schemas.deletion_event import (
    DeletionRequestEvent,
    DeletionRequestType,
)
from app.schemas.events import EventType
from app.services.learner_skill_state import (
    lock_learner,
    rebuild_skill_state,
)
from app.services.outbox import record_event


def process_deletion_request(
    session: Session,
    event: DeletionRequestEvent,
) -> bool:
    """Delete owned data within the caller's transaction."""

    if not session.in_transaction():
        raise RuntimeError("An active transaction is required")

    learner_id = event.data.learner_id
    context_id = event.data.context_id

    is_learner_deletion = event.event_type == DeletionRequestType.LEARNER

    if is_learner_deletion != (context_id is None):
        raise ValueError("Invalid deletion request scope")

    lock_learner(session, learner_id)

    existing = session.get(ProcessedDeletionEvent, event.event_id)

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

    interaction_filter = LearningInteraction.learner_id == learner_id

    if is_learner_deletion:
        session.execute(delete(LearningInteraction).where(interaction_filter))

        session.execute(delete(LearnerSkillState).where(LearnerSkillState.learner_id == learner_id))

        record_event(
            session,
            EventType.LEARNER_DATA_DELETION_COMPLETED,
            {
                "learner_id": learner_id,
                "request_event_id": event.event_id,
            },
        )

    else:
        context_filter = LearningInteraction.context_id == context_id

        affected_skills = session.execute(
            select(SkillEvidence.skill_id, SkillEvidence.skill_code)
            .join(
                LearningInteraction,
                LearningInteraction.interaction_id == SkillEvidence.interaction_id,
            )
            .where(interaction_filter, context_filter)
            .distinct()
        ).all()

        session.execute(
            delete(LearningInteraction).where(
                interaction_filter,
                context_filter,
            )
        )

        session.flush()

        for skill_id, skill_code in affected_skills:
            state = rebuild_skill_state(
                session,
                learner_id,
                skill_id,
                skill_code,
            )

            if state is not None:
                session.flush()

                record_event(
                    session,
                    EventType.LEARNER_SKILL_STATE_UPDATED,
                    {
                        "learner_id": learner_id,
                        "state_id": state.state_id,
                        "skill_id": state.skill_id,
                        "skill_code": state.skill_code,
                        "revision": state.revision,
                    },
                )

        record_event(
            session,
            EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED,
            {
                "learner_id": learner_id,
                "context_id": context_id,
                "request_event_id": event.event_id,
            },
        )

    return True
