"""Continuous transactional outbox publishing worker."""

import logging
import signal
from threading import Event

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import (
    DatabaseSettings,
    MessagingSettings,
    OutboxWorkerSettings,
)
from app.messaging.publisher import EventPublisher
from app.services.outbox_processing import (
    ProcessingResult,
    process_next_event,
)

logger = logging.getLogger(__name__)


def main() -> None:
    """Run the outbox worker until shutdown is requested."""
    logging.basicConfig(
        level=logging.INFO,
        format=("%(asctime)s %(levelname)s %(name)s: %(message)s"),
    )

    database_settings = DatabaseSettings()
    messaging_settings = MessagingSettings()
    worker_settings = OutboxWorkerSettings()

    shutdown_requested = Event()

    def request_shutdown(signum, frame):
        shutdown_requested.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    engine = create_engine(
        database_settings.connection_url(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )

    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    publisher = EventPublisher(messaging_settings)

    logger.info("Outbox worker started")

    try:
        while not shutdown_requested.is_set():
            try:
                with session_factory() as session:
                    result = process_next_event(session, publisher)

                if result == ProcessingResult.NO_EVENTS:
                    if publisher.connection is not None and publisher.connection.is_open:
                        publisher.connection.process_data_events(time_limit=0)

                    shutdown_requested.wait(worker_settings.polling_interval)

                elif result == ProcessingResult.FAILED:
                    publisher.close()

                    shutdown_requested.wait(worker_settings.retry_interval)

            except Exception:
                logger.exception("Outbox processing attempt failed")

                try:
                    publisher.close()
                except Exception:
                    logger.exception("Messaging connection cleanup failed")

                shutdown_requested.wait(worker_settings.retry_interval)

    finally:
        try:
            publisher.close()
        finally:
            engine.dispose()

        logger.info("Outbox worker stopped")


if __name__ == "__main__":
    main()
