"""Persistence model for assessment items."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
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


class ItemOrigin(StrEnum):
    AI_GENERATED = "ai_generated"
    INSTRUCTOR_PROVIDED = "instructor_provided"


class ItemDifficulty(StrEnum):
    FOUNDATIONAL = "foundational"
    STANDARD = "standard"
    ADVANCED = "advanced"


class ItemQuestionType(StrEnum):
    NUMERIC = "numeric"
    MATHEMATICAL_EXPRESSION = "mathematical_expression"
    MULTIPLE_CHOICE = "multiple_choice"


class ItemStatus(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    REJECTED = "rejected"
    RETIRED = "retired"


def enum_type(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


class AssessmentItem(Base):
    """Question bank item targeting one published curriculum objective."""

    __tablename__ = "assessment_items"

    __table_args__ = (
        CheckConstraint(
            "curriculum_revision >= 0",
            name="nonnegative_curriculum_revision",
        ),
        CheckConstraint(
            "origin <> 'instructor_provided' OR created_by_account_id IS NOT NULL",
            name="instructor_author_required",
        ),
        CheckConstraint(
            "(status IN ('validated', 'retired')) = (validated_at IS NOT NULL)",
            name="validation_timestamp",
        ),
        CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name="retirement_timestamp",
        ),
        CheckConstraint(
            "retired_at IS NULL OR retired_at >= validated_at",
            name="retirement_order",
        ),
        CheckConstraint(
            "(status <> 'draft') = (verification_metadata IS NOT NULL)",
            name="verification_metadata_required",
        ),
        CheckConstraint(
            "(status IN ('validated', 'retired')) = (question_content IS NOT NULL)",
            name="verified_question_content",
        ),
        CheckConstraint(
            "(status IN ('validated', 'retired')) = (problem_signature IS NOT NULL)",
            name="verified_problem_signature",
        ),
        CheckConstraint(
            "problem_signature ~ '^[0-9a-f]{64}$'",
            name="valid_signature",
        ),
        CheckConstraint(
            "jsonb_typeof(answer_specification) = 'object' "
            "AND jsonb_typeof(verification_specification) = 'object' "
            "AND jsonb_typeof(source_references) = 'array'",
            name="valid_specification_types",
        ),
        Index(
            "ix_assessment_items_objective",
            "curriculum_id",
            "curriculum_revision",
            "objective_id",
            "status",
        ),
        Index(
            "uq_assessment_items_validated_signature",
            "curriculum_id",
            "curriculum_revision",
            "objective_id",
            "problem_signature",
            unique=True,
            postgresql_where=text("status = 'validated'"),
        ),
    )

    item_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    curriculum_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_revision: Mapped[int] = mapped_column(Integer)
    objective_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    skill_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))

    origin: Mapped[ItemOrigin] = mapped_column(
        enum_type(ItemOrigin, "item_origin"),
    )

    difficulty: Mapped[ItemDifficulty] = mapped_column(
        enum_type(ItemDifficulty, "item_difficulty"),
    )

    question_type: Mapped[ItemQuestionType] = mapped_column(
        enum_type(ItemQuestionType, "item_question_type"),
    )

    status: Mapped[ItemStatus] = mapped_column(
        enum_type(ItemStatus, "item_status"),
        default=ItemStatus.DRAFT,
        server_default="draft",
    )

    question_content: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    answer_specification: Mapped[dict] = mapped_column(JSONB(none_as_null=True))

    verification_specification: Mapped[dict] = mapped_column(JSONB(none_as_null=True))

    source_references: Mapped[list[dict]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    problem_signature: Mapped[str | None] = mapped_column(String(64))

    created_by_account_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        index=True,
    )

    generation_metadata: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    verification_metadata: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
