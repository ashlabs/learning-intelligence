"""Curriculum document upload and processing endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from sqlalchemy import select

from app.api.curriculum import AuthorizedAccount, DatabaseSession
from app.core.config import DocumentStorageSettings
from app.models.curriculum_processing_job import CurriculumProcessingJob
from app.models.curriculum_source import ExtractionStatus
from app.schemas.curriculum import CurriculumRevisionRequest
from app.schemas.curriculum_source import (
    CurriculumSourceResponse,
    DocumentDeletionResponse,
    DocumentUploadResponse,
    ExtractedDocumentResponse,
)
from app.schemas.processing_job import ProcessingJobResponse
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumRevisionError,
    CurriculumStateError,
)
from app.services.curriculum_source import (
    DuplicateSourceError,
    SourceNotFoundError,
    delete_source,
    get_source,
    list_sources,
    upload_source,
)
from app.services.processing_job import (
    ProcessingConflictError,
    schedule_extraction,
)
from app.storage.documents import (
    DocumentValidationError,
    LocalDocumentStorage,
)

router = APIRouter(
    prefix="/api/v1/curricula/{curriculum_id}/sources",
    tags=["Curriculum Sources"],
)


def get_document_storage() -> LocalDocumentStorage:
    """Provide configured document storage."""
    return LocalDocumentStorage(DocumentStorageSettings().directory)


DocumentStorage = Annotated[
    LocalDocumentStorage,
    Depends(get_document_storage),
]


def source_http_error(error: Exception) -> HTTPException:
    """Translate domain errors into HTTP responses."""
    if isinstance(
        error,
        (CurriculumNotFoundError, SourceNotFoundError),
    ):
        return HTTPException(404, detail=str(error))

    if isinstance(error, DocumentValidationError):
        return HTTPException(422, detail=str(error))

    return HTTPException(409, detail=str(error))


@router.post(
    "",
    response_model=DocumentUploadResponse,
    status_code=201,
)
def upload(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    storage: DocumentStorage,
    file: Annotated[UploadFile, File()],
    expected_revision: Annotated[int, Form(ge=0)],
):
    """Upload an original syllabus document."""
    settings = DocumentStorageSettings()

    content = file.file.read(settings.max_file_size_bytes + 1)

    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            413,
            detail="Document exceeds maximum file size",
        )

    try:
        source, revision = upload_source(
            session=session,
            storage=storage,
            account_id=account.account_id,
            curriculum_id=curriculum_id,
            expected_revision=expected_revision,
            filename=file.filename or "",
            content=content,
            max_file_size_bytes=settings.max_file_size_bytes,
        )

        return DocumentUploadResponse(
            source=CurriculumSourceResponse.model_validate(source),
            draft_revision=revision,
        )

    except (
        CurriculumNotFoundError,
        CurriculumStateError,
        CurriculumRevisionError,
        DuplicateSourceError,
        DocumentValidationError,
    ) as error:
        raise source_http_error(error) from None


@router.get("", response_model=list[CurriculumSourceResponse])
def list_documents(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """List uploaded curriculum documents."""
    try:
        return list_sources(
            session,
            account.account_id,
            curriculum_id,
        )
    except CurriculumNotFoundError as error:
        raise source_http_error(error) from None


@router.get(
    "/{source_id}",
    response_model=CurriculumSourceResponse,
)
def retrieve(
    curriculum_id: UUID,
    source_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve document metadata and extraction status."""
    try:
        return get_source(
            session,
            account.account_id,
            curriculum_id,
            source_id,
        )
    except (
        CurriculumNotFoundError,
        SourceNotFoundError,
    ) as error:
        raise source_http_error(error) from None


@router.get("/{source_id}/content")
def download(
    curriculum_id: UUID,
    source_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    storage: DocumentStorage,
):
    """Download the immutable original document."""
    try:
        source = get_source(
            session,
            account.account_id,
            curriculum_id,
            source_id,
        )

        return Response(
            content=storage.read(source.storage_key),
            media_type=source.media_type,
            headers={
                "Content-Disposition": "attachment",
                "X-Content-Type-Options": "nosniff",
            },
        )

    except (
        CurriculumNotFoundError,
        SourceNotFoundError,
    ) as error:
        raise source_http_error(error) from None

    except OSError:
        raise HTTPException(
            503,
            detail="Stored document unavailable",
        ) from None


@router.get(
    "/{source_id}/extracted-text",
    response_model=ExtractedDocumentResponse,
)
def retrieve_extracted_text(
    curriculum_id: UUID,
    source_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve extracted text and source provenance."""
    try:
        source = get_source(
            session,
            account.account_id,
            curriculum_id,
            source_id,
        )

        if source.extraction_status != ExtractionStatus.EXTRACTED:
            raise HTTPException(
                409,
                detail="Document extraction is not complete",
            )

        return ExtractedDocumentResponse(
            source_id=source.source_id,
            curriculum_id=source.curriculum_id,
            extracted_text=source.extracted_text,
            extraction_segments=source.extraction_segments,
        )

    except (
        CurriculumNotFoundError,
        SourceNotFoundError,
    ) as error:
        raise source_http_error(error) from None


@router.post(
    "/{source_id}/extract",
    response_model=ProcessingJobResponse,
    status_code=202,
)
def extract(
    curriculum_id: UUID,
    source_id: UUID,
    request: CurriculumRevisionRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Schedule asynchronous document extraction."""
    try:
        return schedule_extraction(
            session,
            account.account_id,
            curriculum_id,
            source_id,
            request.expected_revision,
        )

    except (
        CurriculumNotFoundError,
        CurriculumStateError,
        CurriculumRevisionError,
        SourceNotFoundError,
        ProcessingConflictError,
    ) as error:
        raise source_http_error(error) from None


@router.get(
    "/{source_id}/jobs",
    response_model=list[ProcessingJobResponse],
)
def list_jobs(
    curriculum_id: UUID,
    source_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve document processing history."""
    try:
        get_source(
            session,
            account.account_id,
            curriculum_id,
            source_id,
        )

        statement = (
            select(CurriculumProcessingJob)
            .where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.source_id == source_id,
            )
            .order_by(CurriculumProcessingJob.created_at.desc())
        )

        return list(session.scalars(statement).all())

    except (
        CurriculumNotFoundError,
        SourceNotFoundError,
    ) as error:
        raise source_http_error(error) from None


@router.delete(
    "/{source_id}",
    response_model=DocumentDeletionResponse,
)
def delete_document(
    curriculum_id: UUID,
    source_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    storage: DocumentStorage,
    expected_revision: Annotated[int, Query(ge=0)],
):
    """Delete an eligible curriculum document."""
    try:
        revision = delete_source(
            session=session,
            storage=storage,
            account_id=account.account_id,
            curriculum_id=curriculum_id,
            source_id=source_id,
            expected_revision=expected_revision,
        )

        return DocumentDeletionResponse(
            source_id=source_id,
            draft_revision=revision,
        )

    except (
        CurriculumNotFoundError,
        CurriculumStateError,
        CurriculumRevisionError,
        SourceNotFoundError,
    ) as error:
        raise source_http_error(error) from None
