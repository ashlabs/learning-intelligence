"""Persistence model for skill mapping."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class AlignmentType(StrEnum):
    DIRECT = "direct"
    PARTIAL = "partial"
    SUPPORTING = "supporting"


class MappingMethod(StrEnum):
    AI_PROPOSED = "ai_proposed"
    MANUAL = "manual"


class MappingReviewStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class SkillMapping(TimestampMixin, Base):
    __tablename__ = "skill_mappings"
    __table_args__ = (
        UniqueConstraint("objective_id", "skill_id", name="uq_skill_mappings_objective_skill"),
        CheckConstraint(
            "(reviewed_at IS NULL) = (reviewed_by_account_id IS NULL)", name="review_metadata_pair"
        ),
        CheckConstraint(
            "review_status = 'proposed' OR reviewed_at IS NOT NULL", name="review_metadata_required"
        ),
    )

    mapping_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    objective_id: Mapped[UUID] = mapped_column(ForeignKey("learning_objectives.objective_id"))
    skill_id: Mapped[UUID] = mapped_column(ForeignKey("canonical_skills.skill_id"), index=True)
    alignment_type: Mapped[AlignmentType] = mapped_column(
        enum_type(AlignmentType, "alignment_type")
    )
    rationale: Mapped[str] = mapped_column(Text)
    mapping_method: Mapped[MappingMethod] = mapped_column(
        enum_type(MappingMethod, "mapping_method")
    )
    review_status: Mapped[MappingReviewStatus] = mapped_column(
        enum_type(MappingReviewStatus, "mapping_review_status"),
        default=MappingReviewStatus.PROPOSED,
        server_default="proposed",
    )
    reviewed_by_account_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
