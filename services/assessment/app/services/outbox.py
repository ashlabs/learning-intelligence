"""Transactional creation of domain events."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.outbox_event import OutboxEvent
from app.schemas.events import (
    EVENT_DATA_SCHEMAS,
    DomainEvent,
    EventType,
)


def record_event(
    session: Session,
    event_type: EventType,
    data: dict[str, Any],
) -> OutboxEvent:
    """Record a validated event within the caller's transaction."""
    data_schema = EVENT_DATA_SCHEMAS[event_type]
    validated_data = data_schema.model_validate(data)

    event = DomainEvent(
        event_id=uuid4(),
        event_type=event_type,
        occurred_at=datetime.now(UTC),
        data=validated_data.model_dump(mode="json"),
    )

    outbox_event = OutboxEvent(
        event_id=event.event_id,
        event_type=event.event_type.value,
        payload=event.model_dump(mode="json"),
        created_at=event.occurred_at,
        retry_count=0,
    )

    session.add(outbox_event)

    return outbox_event
