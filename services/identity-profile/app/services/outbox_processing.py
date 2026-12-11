"""Process pending transactional outbox events."""

import logging
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.messaging.publisher import EventPublisher
from app.models.outbox_event import OutboxEvent
from app.schemas.events import DomainEvent

logger = logging.getLogger(__name__)


class ProcessingResult(StrEnum):
    """Outcome of an outbox processing attempt."""

    NO_EVENTS = "no_events"
    PUBLISHED = "published"
    FAILED = "failed"


def process_next_event(
    session: Session,
    publisher: EventPublisher,
) -> ProcessingResult:
    """Process one pending event within a database transaction."""
    try:
        statement = (
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None))
            .order_by(
                OutboxEvent.retry_count,
                OutboxEvent.created_at,
                OutboxEvent.event_id,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )

        event = session.scalar(statement)

        if event is None:
            session.rollback()
            return ProcessingResult.NO_EVENTS

        try:
            domain_event = DomainEvent.model_validate(event.payload)

            publisher.publish(domain_event)

        except Exception:
            event.retry_count += 1

            logger.exception(
                "Event publication failed: event_id=%s, event_type=%s, retry_count=%s",
                event.event_id,
                event.event_type,
                event.retry_count,
            )

            session.commit()

            return ProcessingResult.FAILED

        event.published_at = datetime.now(UTC)

        session.commit()

        logger.info(
            "Event published: event_id=%s, event_type=%s",
            event.event_id,
            event.event_type,
        )

        return ProcessingResult.PUBLISHED

    except Exception:
        session.rollback()
        raise
