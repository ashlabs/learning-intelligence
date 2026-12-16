"""API response schemas for curriculum processing jobs."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.curriculum_processing_job import (
    ProcessingOperation,
    ProcessingStatus,
)


class ProcessingJobResponse(BaseModel):
    """Public representation of a processing job."""

    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    curriculum_id: UUID
    source_id: UUID | None
    operation_type: ProcessingOperation
    status: ProcessingStatus
    input_revision: int
    attempt_count: int
    error_code: str | None
    error_message: str | None
    diagnostics: dict
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
