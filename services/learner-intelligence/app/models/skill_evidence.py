"""Persistence model for attributed canonical skill evidence."""

from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import enum_type


class AlignmentType(StrEnum):
    DIRECT = "direct"
    PARTIAL = "partial"


class SkillEvidence(Base):
    """Verified evidence attributed to a canonical skill."""

    __tablename__ = "skill_evidence"

    __table_args__ = (
        UniqueConstraint(
            "interaction_id",
            "skill_id",
            name="uq_skill_evidence_interaction_skill",
        ),
    )

    evidence_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    interaction_id: Mapped[UUID] = mapped_column(
        ForeignKey("learning_interactions.interaction_id", ondelete="CASCADE")
    )
    skill_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    skill_code: Mapped[str] = mapped_column(String(80), index=True)
    mapping_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    alignment_type: Mapped[AlignmentType] = mapped_column(
        enum_type(AlignmentType, "alignment_type")
    )
    is_correct: Mapped[bool]
