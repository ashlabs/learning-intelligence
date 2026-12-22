"""Assessment lifecycle protection."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.processed_deletion_event import ProcessedDeletionEvent


def scope_has_been_deleted(
    session: Session,
    learner_id: UUID,
    context_id: UUID,
) -> bool:
    """Check permanent learner or context deletion."""

    event_id = session.scalar(
        select(ProcessedDeletionEvent.event_id)
        .where(
            ProcessedDeletionEvent.learner_id == learner_id,
            or_(
                ProcessedDeletionEvent.context_id.is_(None),
                ProcessedDeletionEvent.context_id == context_id,
            ),
        )
        .limit(1)
    )

    return event_id is not None
