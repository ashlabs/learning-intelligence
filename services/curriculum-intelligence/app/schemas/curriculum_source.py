"""API response schemas for curriculum documents."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.curriculum_source import ExtractionStatus


class CurriculumSourceResponse(BaseModel):
    """Public metadata for an uploaded curriculum document."""

    model_config = ConfigDict(from_attributes=True)

    source_id: UUID
    curriculum_id: UUID
    original_filename: str
    media_type: str
    file_size_bytes: int
    content_hash: str
    extraction_status: ExtractionStatus
    extraction_error: str | None
    uploaded_by_account_id: UUID
    created_at: datetime
    updated_at: datetime
    extracted_at: datetime | None


class ExtractedDocumentResponse(BaseModel):
    """Extracted document content and source provenance."""

    source_id: UUID
    curriculum_id: UUID
    extracted_text: str
    extraction_segments: list[dict]


class DocumentUploadResponse(BaseModel):
    """Result of uploading a curriculum document."""

    source: CurriculumSourceResponse
    draft_revision: int


class DocumentDeletionResponse(BaseModel):
    """Result of deleting a curriculum document."""

    source_id: UUID
    draft_revision: int
