"""RabbitMQ connection management."""

import pika

from app.core.config import MessagingSettings


def create_messaging_connection(
    settings: MessagingSettings,
) -> pika.BlockingConnection:
    """Establish a configured RabbitMQ connection."""
    credentials = pika.PlainCredentials(
        settings.user,
        settings.password.get_secret_value(),
    )

    parameters = pika.ConnectionParameters(
        host=settings.host,
        port=settings.port,
        virtual_host=settings.virtual_host,
        credentials=credentials,
        heartbeat=settings.heartbeat,
        blocked_connection_timeout=(settings.blocked_connection_timeout),
        connection_attempts=settings.connection_attempts,
        retry_delay=settings.retry_delay,
        socket_timeout=5,
        stack_timeout=10,
    )

    return pika.BlockingConnection(parameters)
