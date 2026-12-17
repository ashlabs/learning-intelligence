from unittest.mock import Mock
from uuid import uuid4

from app.messaging.publisher import EventPublisher
from app.models.outbox_event import OutboxEvent
from app.schemas.events import EventType
from app.services.outbox import record_event
from app.services.outbox_processing import (
    ProcessingResult,
    process_next_event,
)


def test_outbox_publication_retry(database_session):
    with database_session.begin():
        event = record_event(
            database_session,
            EventType.LEARNER_SKILL_STATE_UPDATED,
            {
                "learner_id": uuid4(),
                "state_id": uuid4(),
                "skill_id": uuid4(),
                "skill_code": "MATH-001",
                "revision": 1,
            },
        )

        event_id = event.event_id

    publisher = Mock(spec=EventPublisher)
    publisher.publish.side_effect = [
        RuntimeError("Simulated broker failure"),
        None,
    ]

    result = process_next_event(database_session, publisher)

    assert result == ProcessingResult.FAILED

    stored = database_session.get(OutboxEvent, event_id)

    assert stored.published_at is None
    assert stored.retry_count == 1

    result = process_next_event(database_session, publisher)

    assert result == ProcessingResult.PUBLISHED

    stored = database_session.get(OutboxEvent, event_id)

    assert stored.published_at is not None
    assert stored.retry_count == 1

    published_ids = [call.args[0].event_id for call in publisher.publish.call_args_list]

    assert published_ids == [event_id, event_id]

    assert process_next_event(database_session, publisher) == ProcessingResult.NO_EVENTS
