"""Persistence model for verified learning interactions."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import enum_type


class ActivityType(StrEnum):
    DIAGNOSTIC = "diagnostic"
    PRACTICE = "practice"
    REASSESSMENT = "reassessment"


class AssistanceStatus(StrEnum):
    INDEPENDENT = "independent"
    ASSISTED = "assisted"
    UNKNOWN = "unknown"


class LearningInteraction(Base):
    """A verified learner response outcome."""

    __tablename__ = "learning_interactions"

    __table_args__ = (
        CheckConstraint(
            "curriculum_revision >= 0",
            name="nonnegative_curriculum_revision",
        ),
        Index(
            "ix_interactions_learner_chronology",
            "learner_id",
            "occurred_at",
            "interaction_id",
        ),
        Index(
            "ix_interactions_learner_context",
            "learner_id",
            "context_id",
        ),
        Index(
            "ix_interactions_association_objective",
            "curriculum_association_id",
            "objective_id",
        ),
    )

    interaction_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    assessment_attempt_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), unique=True)
    learner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_association_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_revision: Mapped[int] = mapped_column(Integer)
    objective_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    item_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))

    activity_type: Mapped[ActivityType] = mapped_column(enum_type(ActivityType, "activity_type"))
    is_correct: Mapped[bool]
    assistance_status: Mapped[AssistanceStatus] = mapped_column(
        enum_type(AssistanceStatus, "assistance_status")
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
