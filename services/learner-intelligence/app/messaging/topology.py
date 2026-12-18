"""RabbitMQ exchange and queue topology management."""

from app.core.config import MessagingSettings
from app.messaging.connection import create_messaging_connection


def declare_exchange(channel, exchange: str) -> None:
    """Declare the shared durable domain event exchange."""
    channel.exchange_declare(
        exchange=exchange,
        exchange_type="topic",
        durable=True,
        auto_delete=False,
    )


def declare_consumer_queue(
    channel,
    exchange: str,
    queue_name: str,
    routing_keys: list[str],
) -> None:
    """Declare a durable queue with event routing bindings."""
    channel.queue_declare(
        queue=queue_name,
        durable=True,
        exclusive=False,
        auto_delete=False,
    )

    for routing_key in routing_keys:
        channel.queue_bind(
            exchange=exchange,
            queue=queue_name,
            routing_key=routing_key,
        )


def initialize_development_topology(
    settings: MessagingSettings,
) -> None:
    """Initialize development event verification resources."""
    connection = create_messaging_connection(settings)

    try:
        channel = connection.channel()

        declare_exchange(
            channel,
            settings.exchange,
        )

        declare_consumer_queue(
            channel=channel,
            exchange=settings.exchange,
            queue_name="development.learner-intelligence.verification",
            routing_keys=["learner-intelligence.#"],
        )

    finally:
        connection.close()


if __name__ == "__main__":
    initialize_development_topology(MessagingSettings())
    print("Development messaging topology initialized")
