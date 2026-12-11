"""Verify RabbitMQ domain event publication and routing."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from app.core.config import MessagingSettings
from app.messaging.publisher import EventPublisher
from app.messaging.routing import EVENT_ROUTING_KEYS
from app.schemas.events import DomainEvent, EventType


def main() -> None:
    """Publish and retrieve a synthetic domain event."""
    settings = MessagingSettings()
    publisher = EventPublisher(settings)

    try:
        publisher.connect()
        channel = publisher.channel

        queue = channel.queue_declare(
            queue="",
            exclusive=True,
            auto_delete=True,
        )

        queue_name = queue.method.queue

        event = DomainEvent(
            event_id=uuid4(),
            event_type=EventType.LEARNER_CREATED,
            occurred_at=datetime.now(UTC),
            data={"learner_id": str(uuid4())},
        )

        routing_key = EVENT_ROUTING_KEYS[event.event_type]

        channel.queue_bind(
            exchange=settings.exchange,
            queue=queue_name,
            routing_key=routing_key,
        )

        publisher.publish(event)

        print("Publication confirmed")
        print("Event ID:", event.event_id)
        print("Routing key:", routing_key)

        method, properties, body = channel.basic_get(
            queue=queue_name,
            auto_ack=False,
        )

        assert method is not None, "Message not received"

        received = DomainEvent.model_validate_json(body)

        assert received == event
        assert properties.message_id == str(event.event_id)
        assert properties.delivery_mode == 2
        assert properties.content_type == "application/json"
        assert method.routing_key == routing_key

        print("\nReceived event:")
        print(json.dumps(json.loads(body), indent=2))

        channel.basic_ack(delivery_tag=method.delivery_tag)

        print("\nEvent publication verification passed")

    finally:
        publisher.close()


if __name__ == "__main__":
    main()
