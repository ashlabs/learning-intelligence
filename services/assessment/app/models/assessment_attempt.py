"""Immutable assessment response and grading outcomes."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.assessment_item import enum_type
from app.models.assessment_presentation import ActivityType


class AssistanceStatus(StrEnum):
    INDEPENDENT = "independent"
    ASSISTED = "assisted"
    UNKNOWN = "unknown"


class GradingStatus(StrEnum):
    VERIFIED = "verified"
    INVALID = "invalid"
    UNVERIFIABLE = "unverifiable"


class EvidenceStatus(StrEnum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    NOT_ELIGIBLE = "not_eligible"


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"

    __table_args__ = (
        CheckConstraint(
            "(grading_status = 'verified') = (is_correct IS NOT NULL)",
            name="verified_correctness",
        ),
        CheckConstraint(
            "grading_status = 'verified' OR evidence_status = 'not_eligible'",
            name="verified_evidence_required",
        ),
        CheckConstraint(
            "(evidence_status = 'submitted') = (interaction_id IS NOT NULL)",
            name="evidence_acknowledgment",
        ),
        CheckConstraint(
            "submitted_at >= started_at",
            name="submission_order",
        ),
        CheckConstraint(
            "jsonb_typeof(submitted_answer) = 'object'",
            name="valid_submitted_answer",
        ),
        Index(
            "ix_attempts_presentation",
            "presentation_id",
            "submitted_at",
        ),
        Index(
            "ix_attempts_learner_item",
            "learner_id",
            "item_id",
        ),
    )

    assessment_attempt_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
    )

    presentation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "assessment.assessment_presentations.presentation_id",
            ondelete="RESTRICT",
        ),
    )

    item_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "assessment.assessment_items.item_id",
            ondelete="RESTRICT",
        ),
    )

    learner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_association_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))

    activity_type: Mapped[ActivityType] = mapped_column(
        enum_type(ActivityType, "attempt_activity_type"),
    )

    submitted_answer: Mapped[dict] = mapped_column(JSONB)

    assistance_status: Mapped[AssistanceStatus] = mapped_column(
        enum_type(AssistanceStatus, "attempt_assistance_status"),
    )

    grading_status: Mapped[GradingStatus] = mapped_column(
        enum_type(GradingStatus, "attempt_grading_status"),
    )

    grading_reason: Mapped[str] = mapped_column(String(100))

    is_correct: Mapped[bool | None]

    evidence_status: Mapped[EvidenceStatus] = mapped_column(
        enum_type(EvidenceStatus, "attempt_evidence_status"),
    )

    interaction_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        unique=True,
    )

    evidence_error_code: Mapped[str | None] = mapped_column(String(100))

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
