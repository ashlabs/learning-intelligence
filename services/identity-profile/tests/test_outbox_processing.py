"""Tests for transactional outbox event processing."""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.schemas.events import DomainEvent, EventType
from app.services.outbox import record_event
from app.services.outbox_processing import (
    ProcessingResult,
    process_next_event,
)


@pytest.fixture
def event():
    """Construct an unpublished outbox event."""
    return record_event(
        MagicMock(),
        EventType.LEARNER_CREATED,
        {"learner_id": uuid4()},
    )


@pytest.fixture
def session(event):
    """Provide a session containing a pending event."""
    session = MagicMock()
    session.scalar.return_value = event

    return session


@pytest.fixture
def publisher():
    """Provide a synthetic event publisher."""
    return MagicMock()


def test_no_pending_events(session, publisher):
    session.scalar.return_value = None

    result = process_next_event(session, publisher)

    assert result == ProcessingResult.NO_EVENTS

    publisher.publish.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_successful_publication(session, publisher, event):
    result = process_next_event(session, publisher)

    assert result == ProcessingResult.PUBLISHED
    assert event.published_at is not None
    assert event.retry_count == 0

    publisher.publish.assert_called_once_with(DomainEvent.model_validate(event.payload))

    session.commit.assert_called_once()
    session.rollback.assert_not_called()


def test_publication_failure(session, publisher, event):
    publisher.publish.side_effect = RuntimeError("Broker unavailable")

    result = process_next_event(session, publisher)

    assert result == ProcessingResult.FAILED
    assert event.published_at is None
    assert event.retry_count == 1

    session.commit.assert_called_once()
    session.rollback.assert_not_called()


def test_retry_counter_increments(session, publisher, event):
    event.retry_count = 3

    publisher.publish.side_effect = RuntimeError("Broker unavailable")

    result = process_next_event(session, publisher)

    assert result == ProcessingResult.FAILED
    assert event.retry_count == 4
    assert event.published_at is None


def test_success_after_previous_failures(session, publisher, event):
    event.retry_count = 3

    result = process_next_event(session, publisher)

    assert result == ProcessingResult.PUBLISHED
    assert event.published_at is not None
    assert event.retry_count == 3


def test_event_identifier_preserved_on_retry(session, publisher, event):
    original_event_id = event.event_id

    publisher.publish.side_effect = [
        RuntimeError("Broker unavailable"),
        None,
    ]

    first_result = process_next_event(session, publisher)
    second_result = process_next_event(session, publisher)

    assert first_result == ProcessingResult.FAILED
    assert second_result == ProcessingResult.PUBLISHED

    assert event.event_id == original_event_id

    published_events = [call.args[0] for call in publisher.publish.call_args_list]

    assert len(published_events) == 2

    assert all(
        published_event.event_id == original_event_id for published_event in published_events
    )


def test_invalid_payload_not_published(session, publisher, event):
    event.payload = {"invalid": "payload"}

    result = process_next_event(session, publisher)

    assert result == ProcessingResult.FAILED
    assert event.retry_count == 1
    assert event.published_at is None

    publisher.publish.assert_not_called()
    session.commit.assert_called_once()


def test_database_query_failure(session, publisher):
    session.scalar.side_effect = RuntimeError("Database unavailable")

    with pytest.raises(RuntimeError, match="Database unavailable"):
        process_next_event(session, publisher)

    publisher.publish.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_commit_failure_after_publication(session, publisher):
    session.commit.side_effect = RuntimeError("Database commit failed")

    with pytest.raises(RuntimeError, match="Database commit failed"):
        process_next_event(session, publisher)

    publisher.publish.assert_called_once()
    session.rollback.assert_called_once()


def test_commit_failure_after_publication_failure(session, publisher):
    publisher.publish.side_effect = RuntimeError("Broker unavailable")

    session.commit.side_effect = RuntimeError("Database commit failed")

    with pytest.raises(RuntimeError, match="Database commit failed"):
        process_next_event(session, publisher)

    session.rollback.assert_called_once()
