"""Assessment item authoring contracts."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.assessment_item import ItemDifficulty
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
