"""Integration tests for curriculum document processing."""

from io import BytesIO
from uuid import uuid4

import pytest
from reportlab.pdfgen import canvas

from app.models.curriculum_processing_job import ProcessingStatus
from app.models.curriculum_source import ExtractionStatus
from app.schemas.curriculum import CurriculumCreate
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumRevisionError,
    create_curriculum,
    get_curriculum,
)
from app.services.curriculum_source import (
    DuplicateSourceError,
    SourceNotFoundError,
    get_source,
    list_sources,
    upload_source,
)
from app.services.document_processing import (
    ExtractionProcessingResult,
    process_next_extraction,
)
from app.services.processing_job import (
    ProcessingConflictError,
    schedule_extraction,
)
from app.storage.documents import LocalDocumentStorage

DOCUMENT_CONTENT = b"# Mathematics\n\n## Fractions\nAdd and subtract fractions."

MAX_FILE_SIZE = 20 * 1024 * 1024


@pytest.fixture
def account_id():
    return uuid4()


@pytest.fixture
def storage(tmp_path):
    return LocalDocumentStorage(str(tmp_path))


@pytest.fixture
def curriculum(database_session, account_id):
    return create_curriculum(
        database_session,
        account_id,
        CurriculumCreate(
            title="Grade 7 Mathematics",
            subject="Mathematics",
        ),
    )


@pytest.fixture
def source(database_session, storage, account_id, curriculum):
    source, _ = upload_source(
        session=database_session,
        storage=storage,
        account_id=account_id,
        curriculum_id=curriculum.curriculum_id,
        expected_revision=0,
        filename="syllabus.md",
        content=DOCUMENT_CONTENT,
        max_file_size_bytes=MAX_FILE_SIZE,
    )

    return source


@pytest.fixture
def job(database_session, account_id, curriculum, source):
    return schedule_extraction(
        database_session,
        account_id,
        curriculum.curriculum_id,
        source.source_id,
        expected_revision=1,
    )


def test_upload_persists_original(database_session, storage, account_id, curriculum, source):
    assert storage.read(source.storage_key) == DOCUMENT_CONTENT

    assert source.extraction_status == ExtractionStatus.PENDING
    assert source.extracted_text is None

    result = get_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert result.draft_revision == 1


def test_reject_duplicate_upload(database_session, storage, account_id, curriculum, source):
    with pytest.raises(DuplicateSourceError):
        upload_source(
            database_session,
            storage,
            account_id,
            curriculum.curriculum_id,
            1,
            "duplicate.md",
            DOCUMENT_CONTENT,
            MAX_FILE_SIZE,
        )

    assert (
        len(
            list_sources(
                database_session,
                account_id,
                curriculum.curriculum_id,
            )
        )
        == 1
    )

    database_session.refresh(curriculum)
    assert curriculum.draft_revision == 1


def test_reject_stale_upload(database_session, storage, account_id, curriculum, source):
    with pytest.raises(CurriculumRevisionError):
        upload_source(
            database_session,
            storage,
            account_id,
            curriculum.curriculum_id,
            0,
            "another.md",
            b"Another syllabus",
            MAX_FILE_SIZE,
        )


def test_reject_unauthorized_upload(database_session, storage, curriculum):
    with pytest.raises(CurriculumNotFoundError):
        upload_source(
            database_session,
            storage,
            uuid4(),
            curriculum.curriculum_id,
            0,
            "syllabus.md",
            DOCUMENT_CONTENT,
            MAX_FILE_SIZE,
        )


def test_list_sources(database_session, account_id, curriculum, source):
    results = list_sources(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert len(results) == 1
    assert results[0].source_id == source.source_id


def test_reject_unauthorized_source_access(database_session, curriculum, source):
    with pytest.raises(CurriculumNotFoundError):
        get_source(
            database_session,
            uuid4(),
            curriculum.curriculum_id,
            source.source_id,
        )


def test_unknown_source(database_session, account_id, curriculum):
    with pytest.raises(SourceNotFoundError):
        get_source(
            database_session,
            account_id,
            curriculum.curriculum_id,
            uuid4(),
        )


def test_schedule_extraction(job, source):
    assert job.status == ProcessingStatus.PENDING
    assert job.source_id == source.source_id
    assert job.input_revision == 1
    assert job.attempt_count == 0


def test_duplicate_scheduling_returns_existing_job(
    database_session, account_id, curriculum, source, job
):
    result = schedule_extraction(
        database_session,
        account_id,
        curriculum.curriculum_id,
        source.source_id,
        expected_revision=1,
    )

    assert result.job_id == job.job_id


def test_successful_extraction(database_session, storage, curriculum, source, job):
    result = process_next_extraction(database_session, storage)

    assert result == ExtractionProcessingResult.SUCCEEDED

    database_session.refresh(source)
    database_session.refresh(job)
    database_session.refresh(curriculum)

    assert source.extraction_status == ExtractionStatus.EXTRACTED
    assert source.extracted_at is not None
    assert "Add and subtract fractions." in source.extracted_text
    assert len(source.extraction_segments) == 3

    assert job.status == ProcessingStatus.SUCCEEDED
    assert job.attempt_count == 1
    assert job.diagnostics["segment_count"] == 3
    assert job.diagnostics["result_revision"] == 2

    assert curriculum.draft_revision == 2


def test_extraction_without_pending_jobs(database_session, storage):
    assert process_next_extraction(database_session, storage) == ExtractionProcessingResult.NO_JOBS


def test_reject_repeated_successful_extraction(
    database_session, storage, account_id, curriculum, source, job
):
    process_next_extraction(database_session, storage)

    with pytest.raises(ProcessingConflictError):
        schedule_extraction(
            database_session,
            account_id,
            curriculum.curriculum_id,
            source.source_id,
            expected_revision=2,
        )


def test_missing_original_document(database_session, storage, curriculum, source, job):
    storage.delete(source.storage_key)

    result = process_next_extraction(database_session, storage)

    assert result == ExtractionProcessingResult.FAILED

    database_session.refresh(source)
    database_session.refresh(job)
    database_session.refresh(curriculum)

    assert source.extraction_status == ExtractionStatus.FAILED
    assert job.status == ProcessingStatus.FAILED
    assert job.error_code == "DOCUMENT_EXTRACTION_FAILED"
    assert curriculum.draft_revision == 1


def test_document_integrity_failure(database_session, storage, source, job):
    path = storage.resolve_path(source.storage_key)
    path.write_bytes(b"Modified document")

    result = process_next_extraction(database_session, storage)

    assert result == ExtractionProcessingResult.FAILED

    database_session.refresh(job)

    assert job.status == ProcessingStatus.FAILED


def test_retry_failed_extraction(database_session, storage, account_id, curriculum, source, job):
    path = storage.resolve_path(source.storage_key)
    path.write_bytes(b"Modified document")

    assert process_next_extraction(database_session, storage) == ExtractionProcessingResult.FAILED

    path.write_bytes(DOCUMENT_CONTENT)

    retry = schedule_extraction(
        database_session,
        account_id,
        curriculum.curriculum_id,
        source.source_id,
        expected_revision=1,
    )

    assert retry.job_id != job.job_id

    assert (
        process_next_extraction(database_session, storage) == ExtractionProcessingResult.SUCCEEDED
    )

    database_session.refresh(job)
    database_session.refresh(retry)
    database_session.refresh(source)

    assert job.status == ProcessingStatus.FAILED
    assert retry.status == ProcessingStatus.SUCCEEDED
    assert source.extraction_status == ExtractionStatus.EXTRACTED


def test_hybrid_pdf_extraction_persistence(
    database_session,
    storage,
    account_id,
    curriculum,
):
    """Verify persistence of structured PDF extraction results."""
    buffer = BytesIO()
    document = canvas.Canvas(buffer, pagesize=(612, 792))

    document.drawString(72, 720, "Mathematics curriculum")

    document.rect(72, 600, 468, 100)
    document.line(306, 600, 306, 700)
    document.line(72, 650, 540, 650)

    document.drawString(84, 675, "Number Operations")
    document.drawString(318, 675, "Expressions")
    document.drawString(84, 625, "Integer Addition")
    document.drawString(318, 625, "Evaluate Expressions")

    document.save()

    source, _ = upload_source(
        session=database_session,
        storage=storage,
        account_id=account_id,
        curriculum_id=curriculum.curriculum_id,
        expected_revision=0,
        filename="curriculum.pdf",
        content=buffer.getvalue(),
        max_file_size_bytes=MAX_FILE_SIZE,
    )

    job = schedule_extraction(
        database_session,
        account_id,
        curriculum.curriculum_id,
        source.source_id,
        expected_revision=1,
    )

    result = process_next_extraction(
        database_session,
        storage,
    )

    assert result == ExtractionProcessingResult.SUCCEEDED

    database_session.refresh(source)
    database_session.refresh(job)
    database_session.refresh(curriculum)

    assert source.extraction_status == ExtractionStatus.EXTRACTED
    assert job.status == ProcessingStatus.SUCCEEDED
    assert curriculum.draft_revision == 2

    assert len(source.extraction_segments) == 1

    segment = source.extraction_segments[0]

    assert segment["segment_id"] == "page-1"
    assert segment["page_number"] == 1
    assert segment["extraction_method"] == "hybrid"

    assert segment["tables"][0]["rows"] == [
        ["Number Operations", "Expressions"],
        ["Integer Addition", "Evaluate Expressions"],
    ]

    assert "Mathematics curriculum" in source.extracted_text
    assert source.extracted_text.count("Integer Addition") == 1
    assert job.diagnostics["segment_count"] == 1
