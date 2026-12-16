"""Persistence model for curriculum source."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class ExtractionStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    FAILED = "failed"


class CurriculumSource(TimestampMixin, Base):
    __tablename__ = "curriculum_sources"
    __table_args__ = (
        UniqueConstraint(
            "curriculum_id", "content_hash", name="uq_curriculum_sources_curriculum_hash"
        ),
        UniqueConstraint(
            "curriculum_id", "source_id", name="uq_curriculum_sources_curriculum_source"
        ),
        CheckConstraint("file_size_bytes > 0", name="positive_file_size"),
        CheckConstraint("length(content_hash) = 64", name="sha256_length"),
        CheckConstraint(
            "extraction_status != 'extracted' OR (extracted_text IS NOT NULL AND extracted_at IS NOT NULL)",
            name="extraction_metadata_required",
        ),
    )

    source_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    curriculum_id: Mapped[UUID] = mapped_column(ForeignKey("curricula.curriculum_id"))
    original_filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(120))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    extraction_segments: Mapped[list[dict]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    extraction_status: Mapped[ExtractionStatus] = mapped_column(
        enum_type(ExtractionStatus, "extraction_status"),
        default=ExtractionStatus.PENDING,
        server_default="pending",
    )
    extraction_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by_account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
