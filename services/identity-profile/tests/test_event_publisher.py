"""Tests for reliable RabbitMQ event publication."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pika
import pytest

from app.core.config import MessagingSettings
from app.messaging.publisher import EventPublisher
from app.messaging.routing import EVENT_ROUTING_KEYS
from app.schemas.events import DomainEvent, EventType

SERVICE = "app.messaging.publisher"


@pytest.fixture
def settings():
    """Construct synthetic messaging configuration."""
    return MessagingSettings(password="test-password")


@pytest.fixture
def event():
    """Construct a synthetic domain event."""
    return DomainEvent(
        event_id=uuid4(),
        event_type=EventType.LEARNER_CREATED,
        occurred_at=datetime.now(UTC),
        data={"learner_id": str(uuid4())},
    )


@pytest.fixture
def connection():
    """Construct a synthetic RabbitMQ connection."""
    connection = MagicMock()
    connection.is_open = True
    connection.channel.return_value.is_open = True

    return connection


def test_all_event_types_have_routing_keys():
    assert set(EVENT_ROUTING_KEYS) == set(EventType)


def test_routing_keys_are_unique():
    assert len(set(EVENT_ROUTING_KEYS.values())) == len(EVENT_ROUTING_KEYS)


def test_publisher_connection(settings, connection):
    publisher = EventPublisher(settings)

    with patch(
        f"{SERVICE}.create_messaging_connection",
        return_value=connection,
    ):
        publisher.connect()

    channel = connection.channel.return_value

    channel.exchange_declare.assert_called_once_with(
        exchange=settings.exchange,
        exchange_type="topic",
        durable=True,
        auto_delete=False,
    )

    channel.confirm_delivery.assert_called_once()


def test_publish_event(settings, connection, event):
    publisher = EventPublisher(settings)

    with patch(
        f"{SERVICE}.create_messaging_connection",
        return_value=connection,
    ):
        publisher.publish(event)

    channel = connection.channel.return_value

    channel.basic_publish.assert_called_once()

    arguments = channel.basic_publish.call_args.kwargs

    assert arguments["exchange"] == settings.exchange
    assert arguments["routing_key"] == ("identity-profile.learner.created")
    assert arguments["mandatory"] is True

    received = DomainEvent.model_validate_json(arguments["body"])

    assert received == event

    properties = arguments["properties"]

    assert properties.message_id == str(event.event_id)
    assert properties.delivery_mode == 2
    assert properties.content_type == "application/json"
    assert properties.content_encoding == "utf-8"
    assert properties.type == event.event_type.value
    assert properties.app_id == event.source
    assert properties.headers["schema_version"] == 1


def test_connection_reuse(settings, connection, event):
    publisher = EventPublisher(settings)

    with patch(
        f"{SERVICE}.create_messaging_connection",
        return_value=connection,
    ) as connect:
        publisher.publish(event)
        publisher.publish(event)

    connect.assert_called_once()

    assert connection.channel.return_value.basic_publish.call_count == 2


def test_reconnect_after_closed_connection(settings, connection, event):
    publisher = EventPublisher(settings)

    closed_connection = MagicMock()
    closed_connection.is_open = False
    publisher.connection = closed_connection

    with patch(
        f"{SERVICE}.create_messaging_connection",
        return_value=connection,
    ) as connect:
        publisher.publish(event)

    connect.assert_called_once()
    assert publisher.connection is connection


@pytest.mark.parametrize(
    "error",
    [
        pika.exceptions.UnroutableError([]),
        pika.exceptions.NackError([]),
        pika.exceptions.AMQPConnectionError("Connection interrupted"),
    ],
)
def test_publication_failure_propagates(settings, connection, event, error):
    publisher = EventPublisher(settings)

    connection.channel.return_value.basic_publish.side_effect = error

    with (
        patch(
            f"{SERVICE}.create_messaging_connection",
            return_value=connection,
        ),
        pytest.raises(type(error)),
    ):
        publisher.publish(event)


def test_connection_failure(settings, event):
    publisher = EventPublisher(settings)

    with (
        patch(
            f"{SERVICE}.create_messaging_connection",
            side_effect=pika.exceptions.AMQPConnectionError("Broker unavailable"),
        ),
        pytest.raises(pika.exceptions.AMQPConnectionError),
    ):
        publisher.publish(event)

    assert publisher.connection is None
    assert publisher.channel is None


def test_close_connection(settings, connection):
    publisher = EventPublisher(settings)

    publisher.connection = connection
    publisher.channel = connection.channel.return_value

    publisher.close()

    connection.close.assert_called_once()

    assert publisher.connection is None
    assert publisher.channel is None


def test_close_without_connection(settings):
    publisher = EventPublisher(settings)

    publisher.close()

    assert publisher.connection is None
    assert publisher.channel is None
