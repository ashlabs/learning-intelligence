"""Reliable RabbitMQ publication of domain events."""

import pika

from app.core.config import MessagingSettings
from app.messaging.connection import create_messaging_connection
from app.messaging.routing import EVENT_ROUTING_KEYS
from app.messaging.topology import declare_exchange
from app.schemas.events import DomainEvent


class EventPublisher:
    """Publish persistent events with broker confirmations."""

    def __init__(self, settings: MessagingSettings):
        self.settings = settings
        self.connection = None
        self.channel = None

    def connect(self) -> None:
        """Establish a connection and configure the exchange."""
        self.close()

        try:
            self.connection = create_messaging_connection(self.settings)

            self.channel = self.connection.channel()

            declare_exchange(
                self.channel,
                self.settings.exchange,
            )

            self.channel.confirm_delivery()

        except Exception:
            self.close()
            raise

    def publish(self, event: DomainEvent) -> None:
        """Publish an event and require broker confirmation."""
        if (
            self.connection is None
            or not self.connection.is_open
            or self.channel is None
            or not self.channel.is_open
        ):
            self.connect()

        routing_key = EVENT_ROUTING_KEYS[event.event_type]

        properties = pika.BasicProperties(
            content_type="application/json",
            content_encoding="utf-8",
            delivery_mode=2,
            message_id=str(event.event_id),
            type=event.event_type.value,
            app_id=event.source,
            timestamp=int(event.occurred_at.timestamp()),
            headers={
                "schema_version": event.schema_version,
            },
        )

        self.channel.basic_publish(
            exchange=self.settings.exchange,
            routing_key=routing_key,
            body=event.model_dump_json().encode("utf-8"),
            properties=properties,
            mandatory=True,
        )

    def close(self) -> None:
        """Release messaging connection resources."""
        try:
            if self.connection is not None and self.connection.is_open:
                self.connection.close()
        finally:
            self.channel = None
            self.connection = None
