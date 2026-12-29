"""API contracts for canonical skill mapping and human review."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.canonical_skill import CanonicalSkillStatus
from app.models.learning_objective import MappingResolutionStatus
from app.models.skill_mapping import (
    AlignmentType,
    MappingMethod,
    MappingReviewStatus,
)
from app.schemas.curriculum_structure import NonEmptyText


class SkillMappingGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    overwrite_existing: bool = False


class SkillMappingReviewContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: UUID
    alignment_type: AlignmentType
    rationale: NonEmptyText
    review_status: MappingReviewStatus


class ObjectiveSkillMappingReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    resolution_status: Literal["mapped", "unsupported", "ambiguous"]
    resolution_rationale: NonEmptyText
    mappings: list[SkillMappingReviewContent]


class SkillMappingResponse(SkillMappingReviewContent):
    mapping_id: UUID
    skill_code: str
    skill_name: str
    skill_status: CanonicalSkillStatus
    mapping_method: MappingMethod
    reviewed_by_account_id: UUID | None
    reviewed_at: datetime | None


class SkillMappingSuggestion(BaseModel):
    """Unapproved recommendation from a still-current successful generation."""

    status: Literal["mapped", "unsupported", "ambiguous"]
    rationale: NonEmptyText


class ObjectiveSkillMappingResponse(BaseModel):
    objective_id: UUID
    title: str
    resolution_status: MappingResolutionStatus
    resolution_rationale: str | None
    reviewed_by_account_id: UUID | None
    reviewed_at: datetime | None
    mappings: list[SkillMappingResponse]
    ai_suggestion: SkillMappingSuggestion | None = None


class CurriculumSkillMappingResponse(BaseModel):
    curriculum_id: UUID
    draft_revision: int
    objectives: list[ObjectiveSkillMappingResponse]
