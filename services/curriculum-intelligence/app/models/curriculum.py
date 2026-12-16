"""Persistence model for curriculum."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class CurriculumStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    ARCHIVED = "archived"


class Curriculum(TimestampMixin, Base):
    __tablename__ = "curricula"
    __table_args__ = (
        CheckConstraint("draft_revision >= 0", name="nonnegative_revision"),
        CheckConstraint(
            "(approved_at IS NULL) = (approved_by_account_id IS NULL)",
            name="approval_metadata_pair",
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'archived') OR approved_at IS NOT NULL",
            name="approved_metadata_required",
        ),
    )

    curriculum_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(120))
    grade_level: Mapped[str | None] = mapped_column(String(80))
    provider_name: Mapped[str | None] = mapped_column(String(250))
    language: Mapped[str] = mapped_column(String(35))
    created_by_account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), index=True)
    status: Mapped[CurriculumStatus] = mapped_column(
        enum_type(CurriculumStatus, "curriculum_status"),
        default=CurriculumStatus.DRAFT,
        server_default="draft",
    )
    draft_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_account_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
