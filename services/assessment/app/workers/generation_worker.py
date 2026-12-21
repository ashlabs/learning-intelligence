"""Single asynchronous assessment generation worker."""

import logging
import signal
from threading import Event

from app.core.config import AssessmentGenerationSettings, DatabaseSettings
from app.database.connection import (
    create_database_engine,
    create_session_factory,
)
from app.services.generation_processing import (
    GenerationProcessingResult,
    process_next_generation,
    recover_interrupted_generation_jobs,
)

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    shutdown_requested = Event()

    def request_shutdown(signum, frame):
        shutdown_requested.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    settings = AssessmentGenerationSettings()
    engine = create_database_engine(DatabaseSettings())
    session_factory = create_session_factory(engine)

    needs_recovery = True

    try:
        logger.info("Assessment generation worker started")

        while not shutdown_requested.is_set():
            try:
                if needs_recovery:
                    with session_factory() as session:
                        recover_interrupted_generation_jobs(session)

                    needs_recovery = False

                with session_factory() as session:
                    result = process_next_generation(
                        session,
                        settings,
                    )

                if result == GenerationProcessingResult.NO_JOBS:
                    shutdown_requested.wait(1)
                else:
                    logger.info("Generation result: %s", result.value)

            except Exception as error:  # noqa: BLE001
                logger.error(
                    "Generation processing failed: %s",
                    type(error).__name__,
                )

                needs_recovery = True
                shutdown_requested.wait(5)

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
