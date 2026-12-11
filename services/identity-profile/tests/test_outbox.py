"""Tests for transactional domain event creation."""

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.events import (
    EVENT_DATA_SCHEMAS,
    DomainEvent,
    EventType,
)
from app.services.outbox import record_event

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()
ACCOUNT_ID = uuid4()
ACCESS_ID = uuid4()

EVENT_CASES = [
    (
        EventType.LEARNER_CREATED,
        {"learner_id": LEARNER_ID},
    ),
    (
        EventType.LEARNER_ARCHIVED,
        {"learner_id": LEARNER_ID},
    ),
    (
        EventType.LEARNER_RESTORED,
        {"learner_id": LEARNER_ID},
    ),
    (
        EventType.LEARNER_ACCESS_REVOKED,
        {
            "learner_id": LEARNER_ID,
            "account_id": ACCOUNT_ID,
            "learner_access_id": ACCESS_ID,
        },
    ),
    (
        EventType.LEARNING_CONTEXT_ARCHIVED,
        {
            "learner_id": LEARNER_ID,
            "context_id": CONTEXT_ID,
        },
    ),
    (
        EventType.LEARNING_CONTEXT_RESTORED,
        {
            "learner_id": LEARNER_ID,
            "context_id": CONTEXT_ID,
        },
    ),
    (
        EventType.LEARNING_PREFERENCES_UPDATED,
        {"learner_id": LEARNER_ID},
    ),
    (
        EventType.LEARNER_DELETION_REQUESTED,
        {"learner_id": LEARNER_ID},
    ),
    (
        EventType.LEARNING_CONTEXT_DELETION_REQUESTED,
        {
            "learner_id": LEARNER_ID,
            "context_id": CONTEXT_ID,
        },
    ),
]


def test_all_event_types_have_schemas():
    assert set(EVENT_DATA_SCHEMAS) == set(EventType)


@pytest.mark.parametrize(("event_type", "data"), EVENT_CASES)
def test_record_domain_event(event_type, data):
    session = MagicMock()

    event = record_event(session, event_type, data)

    envelope = DomainEvent.model_validate(event.payload)

    assert event.event_type == event_type.value
    assert envelope.event_type == event_type
    assert envelope.event_id == event.event_id
    assert envelope.schema_version == 1
    assert envelope.source == "identity-profile"
    assert envelope.occurred_at == event.created_at
    assert event.retry_count == 0
    assert event.published_at is None

    for key, value in data.items():
        assert envelope.data[key] == str(value)

    session.add.assert_called_once_with(event)


def test_event_creation_does_not_commit():
    session = MagicMock()

    record_event(
        session,
        EventType.LEARNER_CREATED,
        {"learner_id": LEARNER_ID},
    )

    session.commit.assert_not_called()
    session.rollback.assert_not_called()
    session.flush.assert_not_called()


def test_unique_event_identifiers():
    session = MagicMock()

    first = record_event(
        session,
        EventType.LEARNER_CREATED,
        {"learner_id": LEARNER_ID},
    )

    second = record_event(
        session,
        EventType.LEARNER_CREATED,
        {"learner_id": LEARNER_ID},
    )

    assert first.event_id != second.event_id


def test_event_timestamp_is_utc():
    session = MagicMock()

    before = datetime.now(UTC)

    event = record_event(
        session,
        EventType.LEARNER_ARCHIVED,
        {"learner_id": LEARNER_ID},
    )

    after = datetime.now(UTC)

    assert before <= event.created_at <= after
    assert event.created_at.tzinfo == UTC


@pytest.mark.parametrize(
    ("event_type", "data"),
    [
        (
            EventType.LEARNER_CREATED,
            {},
        ),
        (
            EventType.LEARNER_CREATED,
            {"learner_id": "invalid-uuid"},
        ),
        (
            EventType.LEARNER_CREATED,
            {
                "learner_id": LEARNER_ID,
                "display_name": "Sensitive attribute",
            },
        ),
        (
            EventType.LEARNING_CONTEXT_ARCHIVED,
            {"learner_id": LEARNER_ID},
        ),
        (
            EventType.LEARNER_ACCESS_REVOKED,
            {
                "learner_id": LEARNER_ID,
                "account_id": ACCOUNT_ID,
            },
        ),
    ],
)
def test_invalid_event_data_rejected(event_type, data):
    session = MagicMock()

    with pytest.raises(ValidationError):
        record_event(session, event_type, data)

    session.add.assert_not_called()
    session.commit.assert_not_called()


def test_context_preference_event():
    session = MagicMock()

    event = record_event(
        session,
        EventType.LEARNING_PREFERENCES_UPDATED,
        {
            "learner_id": LEARNER_ID,
            "context_id": CONTEXT_ID,
        },
    )

    assert event.payload["data"] == {
        "learner_id": str(LEARNER_ID),
        "context_id": str(CONTEXT_ID),
        "curriculum_association_id": None,
    }


def test_unsupported_event_schema_version():
    session = MagicMock()

    event = record_event(
        session,
        EventType.LEARNER_CREATED,
        {"learner_id": LEARNER_ID},
    )

    payload = {
        **event.payload,
        "schema_version": 2,
    }

    with pytest.raises(ValidationError):
        DomainEvent.model_validate(payload)
