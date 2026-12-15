"""Single curriculum processing worker for extraction and generation."""

import logging
import signal
from threading import Event

from app.core.config import (
    CurriculumGenerationSettings,
    DatabaseSettings,
    DocumentStorageSettings,
)
from app.database.connection import create_database_engine, create_session_factory
from app.generation.curriculum import CurriculumGenerator
from app.llm.factory import create_llm_provider
from app.services.document_processing import ExtractionProcessingResult, process_next_extraction
from app.services.structure_processing import (
    StructureProcessingResult,
    process_next_structure_generation,
    recover_interrupted_generation,
)
from app.storage.documents import LocalDocumentStorage

logger = logging.getLogger(__name__)


def main() -> None:
    """Process extraction and generation jobs using independent transactions."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    shutdown_requested = Event()

    def request_shutdown(signum, frame):
        shutdown_requested.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)
    storage = LocalDocumentStorage(DocumentStorageSettings().directory)
    settings = CurriculumGenerationSettings()
    generator = CurriculumGenerator(provider=create_llm_provider(settings), settings=settings)
    engine = create_database_engine(DatabaseSettings())
    session_factory = create_session_factory(engine)
    try:
        # Deployment invariant: only one processing worker runs at a time.
        with session_factory() as session:
            recover_interrupted_generation(session)
        logger.info("Curriculum processing worker started")
        while not shutdown_requested.is_set():
            try:
                with session_factory() as session:
                    extraction = process_next_extraction(session, storage)
                if shutdown_requested.is_set():
                    break
                with session_factory() as session:
                    generation = process_next_structure_generation(session, generator)
                if (
                    extraction == ExtractionProcessingResult.NO_JOBS
                    and generation == StructureProcessingResult.NO_JOBS
                ):
                    shutdown_requested.wait(1)
            except Exception:
                logger.exception("Processing attempt failed")
                shutdown_requested.wait(5)
    finally:
        engine.dispose()
        logger.info("Curriculum processing worker stopped")


if __name__ == "__main__":
    main()
