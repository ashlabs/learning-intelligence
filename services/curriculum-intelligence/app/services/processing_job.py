"""Scheduling of curriculum document processing jobs."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.models.curriculum_source import (
    CurriculumSource,
    ExtractionStatus,
)
from app.services.curriculum import (
    get_curriculum,
    validate_draft,
    validate_revision,
)
from app.services.curriculum_source import SourceNotFoundError


class ProcessingConflictError(Exception):
    """The requested processing operation cannot be scheduled."""


def schedule_extraction(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    source_id: UUID,
    expected_revision: int,
) -> CurriculumProcessingJob:
    """Schedule extraction of an uploaded curriculum document."""
    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        source = session.scalar(
            select(CurriculumSource).where(
                CurriculumSource.curriculum_id == curriculum_id,
                CurriculumSource.source_id == source_id,
            )
        )

        if source is None:
            raise SourceNotFoundError("Curriculum source not found")

        existing = session.scalar(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.source_id == source_id,
                CurriculumProcessingJob.operation_type == ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [
                        ProcessingStatus.PENDING,
                        ProcessingStatus.RUNNING,
                    ]
                ),
            )
        )

        if existing is not None:
            return existing

        if source.extraction_status == ExtractionStatus.EXTRACTED:
            raise ProcessingConflictError("Document has already been extracted")

        source.extraction_status = ExtractionStatus.PENDING
        source.extraction_error = None

        job = CurriculumProcessingJob(
            curriculum_id=curriculum_id,
            source_id=source_id,
            operation_type=ProcessingOperation.TEXT_EXTRACTION,
            status=ProcessingStatus.PENDING,
            input_revision=curriculum.draft_revision,
        )

        session.add(job)
        session.commit()

        return job

    except Exception:
        session.rollback()
        raise
