"""Persistence model for asynchronous assessment generation."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.assessment_item import (
    ItemDifficulty,
    ItemQuestionType,
    enum_type,
)


class GenerationJobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class GenerationJob(Base):
    """Bounded asynchronous question generation request."""

    __tablename__ = "generation_jobs"

    __table_args__ = (
        CheckConstraint(
            "curriculum_revision >= 0",
            name="nonnegative_revision",
        ),
        CheckConstraint(
            "max_attempts BETWEEN 1 AND 6",
            name="valid_attempt_budget",
        ),
        CheckConstraint(
            "attempt_count BETWEEN 0 AND max_attempts",
            name="bounded_attempt_count",
        ),
        CheckConstraint(
            "(status = 'succeeded') = (result_item_id IS NOT NULL)",
            name="successful_result_required",
        ),
        CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)",
            name="failure_reason_required",
        ),
        CheckConstraint(
            "(status IN ('succeeded', 'failed')) = (completed_at IS NOT NULL)",
            name="completion_timestamp",
        ),
        CheckConstraint(
            "(status = 'pending') = (started_at IS NULL)",
            name="start_timestamp",
        ),
        CheckConstraint(
            "jsonb_typeof(input_snapshot) = 'object' "
            "AND jsonb_typeof(generation_config) = 'object' "
            "AND jsonb_typeof(attempt_diagnostics) = 'array'",
            name="valid_json_types",
        ),
        Index(
            "ix_generation_jobs_queue",
            "status",
            "created_at",
        ),
        Index(
            "uq_generation_jobs_active_scope",
            "requested_by_account_id",
            "curriculum_id",
            "curriculum_revision",
            "objective_id",
            "skill_id",
            "difficulty",
            "question_type",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running')"),
        ),
    )

    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    requested_by_account_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        index=True,
    )

    curriculum_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_revision: Mapped[int] = mapped_column(Integer)
    objective_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    skill_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))

    difficulty: Mapped[ItemDifficulty] = mapped_column(
        enum_type(ItemDifficulty, "generation_difficulty"),
    )

    question_type: Mapped[ItemQuestionType] = mapped_column(
        enum_type(ItemQuestionType, "generation_question_type"),
    )

    status: Mapped[GenerationJobStatus] = mapped_column(
        enum_type(GenerationJobStatus, "generation_job_status"),
        default=GenerationJobStatus.PENDING,
        server_default="pending",
    )

    input_snapshot: Mapped[dict] = mapped_column(JSONB)
    generation_config: Mapped[dict] = mapped_column(JSONB)

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )

    max_attempts: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(Integer)

    attempt_diagnostics: Mapped[list[dict]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    result_item_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "assessment.assessment_items.item_id",
            ondelete="RESTRICT",
        ),
    )

    error_code: Mapped[str | None] = mapped_column(String(100))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
