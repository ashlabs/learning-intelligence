"""Execution of curriculum document extraction jobs."""

import hashlib
import logging
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction.documents import (
    DocumentExtractionError,
    extract_document,
)
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.models.curriculum_source import (
    CurriculumSource,
    ExtractionStatus,
)
from app.storage.documents import LocalDocumentStorage

logger = logging.getLogger(__name__)


class ExtractionProcessingResult(StrEnum):
    """Outcome of a document processing attempt."""

    NO_JOBS = "no_jobs"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def process_next_extraction(
    session: Session,
    storage: LocalDocumentStorage,
) -> ExtractionProcessingResult:
    """Execute one pending extraction job."""
    try:
        statement = (
            select(CurriculumProcessingJob)
            .where(
                CurriculumProcessingJob.operation_type == ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status == ProcessingStatus.PENDING,
            )
            .order_by(
                CurriculumProcessingJob.created_at,
                CurriculumProcessingJob.job_id,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )

        job = session.scalar(statement)

        if job is None:
            session.rollback()
            return ExtractionProcessingResult.NO_JOBS

        curriculum = session.get(
            Curriculum,
            job.curriculum_id,
            with_for_update=True,
        )

        source = session.get(
            CurriculumSource,
            job.source_id,
        )

        job.status = ProcessingStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempt_count += 1

        try:
            if curriculum is None or source is None:
                raise DocumentExtractionError("Curriculum or source no longer exists")

            if curriculum.status != CurriculumStatus.DRAFT:
                raise DocumentExtractionError("Curriculum is not in draft status")

            source.extraction_status = ExtractionStatus.PROCESSING

            content = storage.read(source.storage_key)

            if hashlib.sha256(content).hexdigest() != source.content_hash:
                raise DocumentExtractionError("Document integrity verification failed")

            result = extract_document(
                content,
                source.media_type,
            )

        except DocumentExtractionError, OSError:
            logger.exception(
                "Document extraction failed: job_id=%s",
                job.job_id,
            )

            job.status = ProcessingStatus.FAILED
            job.error_code = "DOCUMENT_EXTRACTION_FAILED"
            job.error_message = "Document extraction could not be completed"
            job.completed_at = datetime.now(UTC)

            if source is not None:
                source.extraction_status = ExtractionStatus.FAILED
                source.extraction_error = job.error_message

            session.commit()

            return ExtractionProcessingResult.FAILED

        source.extracted_text = result.text
        source.extraction_segments = result.segments
        source.extraction_status = ExtractionStatus.EXTRACTED
        source.extraction_error = None
        source.extracted_at = datetime.now(UTC)

        curriculum.draft_revision += 1

        job.status = ProcessingStatus.SUCCEEDED
        job.completed_at = datetime.now(UTC)
        job.diagnostics = {
            "segment_count": len(result.segments),
            "character_count": len(result.text),
            "result_revision": curriculum.draft_revision,
        }

        session.commit()

        logger.info(
            "Document extraction completed: job_id=%s",
            job.job_id,
        )

        return ExtractionProcessingResult.SUCCEEDED

    except Exception:
        session.rollback()
        raise
