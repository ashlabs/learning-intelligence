"""Schemas for curriculum readiness, approval, and publication."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.models.curriculum import CurriculumStatus
from app.schemas.curriculum import (
    CurriculumResponse,
    CurriculumRevisionRequest,
)
from app.schemas.curriculum_structure import CurriculumStructureResponse
from app.schemas.prerequisite import PrerequisiteGraphResponse
from app.schemas.skill_mapping import CurriculumSkillMappingResponse


class CurriculumReadinessIssue(BaseModel):
    """A condition preventing curriculum approval."""

    code: str
    message: str
    objective_ids: list[UUID] = []


class CurriculumReadinessResponse(BaseModel):
    """Current readiness of a curriculum for approval."""

    curriculum_id: UUID
    status: CurriculumStatus
    draft_revision: int
    ready: bool
    issues: list[CurriculumReadinessIssue]


class CurriculumApprovalRequest(CurriculumRevisionRequest):
    """Explicit approval of a reviewed curriculum."""

    prerequisites_reviewed: Literal[True]


class PublishedCurriculumResponse(BaseModel):
    """Immutable curriculum representation for downstream services."""

    curriculum: CurriculumResponse
    structure: CurriculumStructureResponse
    prerequisites: PrerequisiteGraphResponse
    skill_mappings: CurriculumSkillMappingResponse
