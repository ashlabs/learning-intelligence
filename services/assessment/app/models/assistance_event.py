"""Persisted assessment assistance exposure."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.assessment_item import enum_type


class AssistanceType(StrEnum):
    GUIDING_QUESTION = "guiding_question"
    CONCEPTUAL_HINT = "conceptual_hint"
    PROCEDURAL_HINT = "procedural_hint"
    WORKED_EXPLANATION = "worked_explanation"
    RESOURCE_RECOMMENDATION = "resource_recommendation"


class AssistanceTrigger(StrEnum):
    LEARNER = "learner"
    ORCHESTRATION = "orchestration"


class AssistanceEvent(Base):
    __tablename__ = "assistance_events"

    __table_args__ = (
        CheckConstraint(
            "sequence_number >= 1",
            name="positive_sequence",
        ),
        CheckConstraint(
            "jsonb_typeof(content) = 'object'",
            name="valid_assistance_content",
        ),
        UniqueConstraint(
            "presentation_id",
            "sequence_number",
            name="uq_assistance_events_presentation_sequence",
        ),
    )

    assistance_id: Mapped[UUID] = mapped_column(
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

    assistance_type: Mapped[AssistanceType] = mapped_column(
        enum_type(AssistanceType, "assistance_type"),
    )

    triggered_by: Mapped[AssistanceTrigger] = mapped_column(
        enum_type(AssistanceTrigger, "assistance_trigger"),
    )

    sequence_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
