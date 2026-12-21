"""Assessment item authoring contracts."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.assessment_item import ItemDifficulty, ItemOrigin, ItemQuestionType, ItemStatus
from app.schemas.math_item import MathItemCandidate


class SourceSegmentReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: UUID
    segment_id: Annotated[
        str,
        StringConstraints(min_length=1, max_length=256),
    ]


class AssessmentItemDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    curriculum_id: UUID
    curriculum_revision: int = Field(
        ge=0,
        le=2147483647,
        strict=True,
    )
    objective_id: UUID
    skill_id: UUID | None = None
    difficulty: ItemDifficulty
    candidate: MathItemCandidate

    source_references: tuple[SourceSegmentReference, ...] = Field(
        default=(),
        max_length=32,
    )


class AssessmentItemAuthorResponse(BaseModel):
    """Authorized instructor representation of an assessment item."""

    model_config = ConfigDict(from_attributes=True)

    item_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    skill_id: UUID | None

    origin: ItemOrigin
    difficulty: ItemDifficulty
    question_type: ItemQuestionType
    status: ItemStatus

    question_content: dict | None
    answer_specification: dict
    verification_specification: dict
    source_references: list[SourceSegmentReference]
    verification_metadata: dict | None

    created_by_account_id: UUID | None
    created_at: datetime
    updated_at: datetime
    validated_at: datetime | None
    retired_at: datetime | None
    generation_metadata: dict | None


class AssessmentItemListResponse(BaseModel):
    items: list[AssessmentItemAuthorResponse]
    total: int
    limit: int
    offset: int
