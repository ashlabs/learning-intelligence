"""Curriculum document persistence and retrieval."""

import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingStatus,
)
from app.models.curriculum_source import CurriculumSource
from app.models.unit import Unit
from app.services.curriculum import (
    CurriculumStateError,
    get_curriculum,
    validate_draft,
    validate_revision,
)
from app.storage.documents import (
    LocalDocumentStorage,
    validate_document,
)

logger = logging.getLogger(__name__)


class DuplicateSourceError(Exception):
    """The same document already exists in the curriculum."""


class SourceNotFoundError(Exception):
    """The requested source does not exist."""


def upload_source(
    session: Session,
    storage: LocalDocumentStorage,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
    filename: str,
    content: bytes,
    max_file_size_bytes: int,
) -> tuple[CurriculumSource, int]:
    """Store an original syllabus and persist its metadata."""
    document = validate_document(
        filename,
        content,
        max_file_size_bytes,
    )

    storage_key = None

    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        existing = session.scalar(
            select(CurriculumSource.source_id).where(
                CurriculumSource.curriculum_id == curriculum_id,
                CurriculumSource.content_hash == document.content_hash,
            )
        )

        if existing is not None:
            raise DuplicateSourceError("Document already exists in this curriculum")

        source_id = uuid4()

        storage_key = storage.save(
            curriculum_id,
            source_id,
            content,
        )

        source = CurriculumSource(
            source_id=source_id,
            curriculum_id=curriculum_id,
            original_filename=document.original_filename,
            media_type=document.media_type,
            file_size_bytes=document.file_size_bytes,
            content_hash=document.content_hash,
            storage_key=storage_key,
            uploaded_by_account_id=account_id,
        )

        session.add(source)
        curriculum.draft_revision += 1

        session.flush()

        revision = curriculum.draft_revision

    except Exception:
        session.rollback()

        if storage_key is not None:
            try:
                storage.delete(storage_key)
            except OSError:
                logger.exception("Document storage cleanup failed")

        raise

    try:
        session.commit()
    except Exception:
        session.rollback()

        logger.exception("Document upload commit failed; stored file retained for reconciliation")

        raise

    return source, revision


def list_sources(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> list[CurriculumSource]:
    """Retrieve sources belonging to an accessible curriculum."""
    get_curriculum(session, account_id, curriculum_id)

    statement = (
        select(CurriculumSource)
        .where(CurriculumSource.curriculum_id == curriculum_id)
        .order_by(
            CurriculumSource.created_at,
            CurriculumSource.source_id,
        )
    )

    return list(session.scalars(statement).all())


def get_source(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    source_id: UUID,
) -> CurriculumSource:
    """Retrieve an authorized curriculum source."""
    get_curriculum(session, account_id, curriculum_id)

    source = session.scalar(
        select(CurriculumSource).where(
            CurriculumSource.curriculum_id == curriculum_id,
            CurriculumSource.source_id == source_id,
        )
    )

    if source is None:
        raise SourceNotFoundError("Curriculum source not found")

    return source


def delete_source(
    session: Session,
    storage: LocalDocumentStorage,
    account_id: UUID,
    curriculum_id: UUID,
    source_id: UUID,
    expected_revision: int,
) -> int:
    """Delete an eligible source and its processing history."""
    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        if curriculum.approved_at is not None:
            raise CurriculumStateError("Previously approved curricula cannot be modified")

        source = get_source(
            session,
            account_id,
            curriculum_id,
            source_id,
        )

        existing_unit = session.scalar(
            select(Unit.unit_id).where(Unit.curriculum_id == curriculum_id).limit(1)
        )

        if existing_unit is not None:
            raise CurriculumStateError(
                "Sources cannot be deleted after curriculum structure has been created"
            )

        active_job = session.scalar(
            select(CurriculumProcessingJob.job_id)
            .where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.status.in_(
                    [
                        ProcessingStatus.PENDING,
                        ProcessingStatus.RUNNING,
                    ]
                ),
            )
            .limit(1)
        )

        if active_job is not None:
            raise CurriculumStateError("Sources cannot be deleted during active processing")

        jobs = session.scalars(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.source_id == source_id,
            )
        ).all()

        storage_key = source.storage_key

        for job in jobs:
            session.delete(job)

        session.flush()

        session.delete(source)

        curriculum.draft_revision += 1

        session.flush()

        revision = curriculum.draft_revision

        session.commit()

    except Exception:
        session.rollback()
        raise

    try:
        storage.delete(storage_key)

    except OSError:
        logger.exception(
            "Deleted source file requires filesystem cleanup: source_id=%s",
            source_id,
        )

    return revision
