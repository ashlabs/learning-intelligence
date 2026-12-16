"""Persistence model for learning objective."""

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


class MappingResolutionStatus(StrEnum):
    PENDING = "pending"
    MAPPED = "mapped"
    UNSUPPORTED = "unsupported"
    AMBIGUOUS = "ambiguous"


class LearningObjective(TimestampMixin, Base):
    __tablename__ = "learning_objectives"
    __table_args__ = (
        UniqueConstraint(
            "topic_id",
            "sequence_order",
            name="uq_learning_objectives_sibling_order",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("sequence_order > 0", name="positive_sequence_order"),
    )

    objective_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    topic_id: Mapped[UUID] = mapped_column(ForeignKey("topics.topic_id"))
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text)
    sequence_order: Mapped[int] = mapped_column(Integer)
    source_references: Mapped[list[dict]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )

    success_criteria: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    mapping_resolution_status: Mapped[MappingResolutionStatus] = mapped_column(
        enum_type(MappingResolutionStatus, "mapping_resolution_status"),
        default=MappingResolutionStatus.PENDING,
        server_default="pending",
    )
    mapping_reviewed_by_account_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    mapping_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mapping_resolution_rationale: Mapped[str | None] = mapped_column(Text)
