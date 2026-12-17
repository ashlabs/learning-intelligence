"""Consume learner and learning context deletion requests."""

import logging

from app.core.config import DatabaseSettings, MessagingSettings
from app.database.connection import (
    create_database_engine,
    create_session_factory,
)
from app.messaging.connection import create_messaging_connection
from app.messaging.topology import declare_consumer_queue, declare_exchange
from app.schemas.deletion_event import (
    DeletionRequestEvent,
    DeletionRequestType,
)
from app.services.data_deletion import process_deletion_request

logger = logging.getLogger(__name__)

QUEUE_NAME = "learner-intelligence.deletions"

ROUTING_KEYS = {
    DeletionRequestType.LEARNER: ("identity-profile.learner.deletion-requested"),
    DeletionRequestType.CONTEXT: ("identity-profile.context.deletion-requested"),
}


def handle_delivery(channel, method, body, session_factory):
    try:
        event = DeletionRequestEvent.model_validate_json(body)

        if method.routing_key != ROUTING_KEYS[event.event_type]:
            raise ValueError("Invalid deletion routing key")

        if (event.event_type == DeletionRequestType.LEARNER) != (event.data.context_id is None):
            raise ValueError("Invalid deletion request scope")

    except ValueError:
        logger.warning("Rejected invalid deletion request")

        channel.basic_reject(
            delivery_tag=method.delivery_tag,
            requeue=False,
        )
        return

    try:
        with session_factory() as session, session.begin():
            process_deletion_request(session, event)

    except Exception:
        logger.exception(
            "Deletion processing failed: event_id=%s",
            event.event_id,
        )

        channel.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=True,
        )
        raise

    channel.basic_ack(delivery_tag=method.delivery_tag)


def main():
    logging.basicConfig(level=logging.INFO)

    settings = MessagingSettings()
    engine = create_database_engine(DatabaseSettings())
    session_factory = create_session_factory(engine)
    connection = None

    try:
        connection = create_messaging_connection(settings)
        channel = connection.channel()

        declare_exchange(channel, settings.exchange)

        declare_consumer_queue(
            channel=channel,
            exchange=settings.exchange,
            queue_name=QUEUE_NAME,
            routing_keys=list(ROUTING_KEYS.values()),
        )

        channel.basic_qos(prefetch_count=1)

        def consume(channel, method, properties, body):
            handle_delivery(channel, method, body, session_factory)

        channel.basic_consume(
            queue=QUEUE_NAME,
            on_message_callback=consume,
            auto_ack=False,
        )

        logger.info("Deletion consumer started")
        channel.start_consuming()

    finally:
        try:
            if connection is not None and connection.is_open:
                connection.close()
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
