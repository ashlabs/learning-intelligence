"""Persistence model for curriculum processing job."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class ProcessingOperation(StrEnum):
    TEXT_EXTRACTION = "text_extraction"
    STRUCTURE_GENERATION = "structure_generation"
    PREREQUISITE_GENERATION = "prerequisite_generation"
    SKILL_MAPPING_GENERATION = "skill_mapping_generation"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class CurriculumProcessingJob(TimestampMixin, Base):
    __tablename__ = "curriculum_processing_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["curriculum_id", "source_id"],
            ["curriculum_sources.curriculum_id", "curriculum_sources.source_id"],
            name="fk_processing_jobs_curriculum_source",
        ),
        CheckConstraint(
            "attempt_count >= 0 AND input_revision >= 0", name="nonnegative_attempt_revision"
        ),
        CheckConstraint(
            "(operation_type = 'text_extraction') = (source_id IS NOT NULL)",
            name="extraction_source_required",
        ),
        Index(
            "uq_processing_jobs_active_generation",
            "curriculum_id",
            unique=True,
            postgresql_where=text(
                "operation_type != 'text_extraction' AND status IN ('pending', 'running')"
            ),
        ),
        Index(
            "uq_processing_jobs_active_extraction",
            "source_id",
            unique=True,
            postgresql_where=text(
                "operation_type = 'text_extraction' AND status IN ('pending', 'running')"
            ),
        ),
    )

    job_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    curriculum_id: Mapped[UUID] = mapped_column(ForeignKey("curricula.curriculum_id"), index=True)
    source_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    operation_type: Mapped[ProcessingOperation] = mapped_column(
        enum_type(ProcessingOperation, "processing_operation")
    )
    status: Mapped[ProcessingStatus] = mapped_column(
        enum_type(ProcessingStatus, "processing_status"),
        default=ProcessingStatus.PENDING,
        server_default="pending",
    )
    input_revision: Mapped[int] = mapped_column(Integer)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)
    diagnostics: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
