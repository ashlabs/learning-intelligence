"""Continuous curriculum document processing worker."""

import logging
import signal
from threading import Event

from app.core.config import (
    DatabaseSettings,
    DocumentStorageSettings,
)
from app.database.connection import (
    create_database_engine,
    create_session_factory,
)
from app.services.document_processing import (
    ExtractionProcessingResult,
    process_next_extraction,
)
from app.storage.documents import LocalDocumentStorage

logger = logging.getLogger(__name__)


def main() -> None:
    """Process pending document extraction jobs."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    shutdown_requested = Event()

    def request_shutdown(signum, frame):
        shutdown_requested.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    storage_settings = DocumentStorageSettings()
    storage = LocalDocumentStorage(storage_settings.directory)

    engine = create_database_engine(DatabaseSettings())
    session_factory = create_session_factory(engine)

    logger.info("Curriculum processing worker started")

    try:
        while not shutdown_requested.is_set():
            try:
                with session_factory() as session:
                    result = process_next_extraction(
                        session,
                        storage,
                    )

                if result == ExtractionProcessingResult.NO_JOBS:
                    shutdown_requested.wait(1)

            except Exception:
                logger.exception("Processing attempt failed")
                shutdown_requested.wait(5)

    finally:
        engine.dispose()
        logger.info("Curriculum processing worker stopped")


if __name__ == "__main__":
    main()
