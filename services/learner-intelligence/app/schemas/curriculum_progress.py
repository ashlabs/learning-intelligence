"""Curriculum-specific learner progress contracts."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.learner_skill_state import LearnerSkillStateResponse


class MappedSkillProgress(BaseModel):
    mapping_id: UUID
    skill_id: UUID
    skill_code: str
    state: LearnerSkillStateResponse | None


class ObjectiveProgress(BaseModel):
    objective_id: UUID
    resolution_status: str
    coverage_status: Literal["direct", "partial", "mixed", "unavailable"]
    direct_skill_progress: list[MappedSkillProgress]
    partial_skill_progress: list[MappedSkillProgress]


class CurriculumProgressResponse(BaseModel):
    learner_id: UUID
    context_id: UUID
    curriculum_association_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    association_status: str
    curriculum_status: str
    objectives: list[ObjectiveProgress]
