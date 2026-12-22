"""Learner-specific assessment presentations."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.assessment_item import enum_type


class ActivityType(StrEnum):
    DIAGNOSTIC = "diagnostic"
    PRACTICE = "practice"
    REASSESSMENT = "reassessment"


class PresentationStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"


class AssessmentPresentation(Base):
    """Delivery of a verified question to an authorized learner."""

    __tablename__ = "assessment_presentations"

    __table_args__ = (
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name="completion_timestamp",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at",
            name="completion_order",
        ),
        Index(
            "ix_presentations_learner_item",
            "learner_id",
            "item_id",
        ),
        Index(
            "ix_presentations_learner_context",
            "learner_id",
            "context_id",
        ),
        Index(
            "ix_presentations_association",
            "curriculum_association_id",
        ),
    )

    presentation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    learner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_association_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    requested_by_account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))

    item_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "assessment.assessment_items.item_id",
            ondelete="RESTRICT",
        ),
    )

    activity_type: Mapped[ActivityType] = mapped_column(
        enum_type(ActivityType, "presentation_activity_type"),
    )

    status: Mapped[PresentationStatus] = mapped_column(
        enum_type(PresentationStatus, "presentation_status"),
        default=PresentationStatus.ACTIVE,
        server_default="active",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
