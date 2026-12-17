"""Skill evidence retrieval contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.models.learning_interaction import ActivityType, AssistanceStatus
from app.models.skill_evidence import AlignmentType


class SkillEvidenceResponse(BaseModel):
    evidence_id: UUID
    interaction_id: UUID
    assessment_attempt_id: UUID

    skill_id: UUID
    skill_code: str
    mapping_id: UUID
    alignment_type: AlignmentType

    context_id: UUID
    curriculum_association_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    item_id: UUID

    activity_type: ActivityType
    assistance_status: AssistanceStatus
    skill_is_correct: bool
    interaction_is_correct: bool

    occurred_at: datetime
    recorded_at: datetime


class SkillEvidencePage(BaseModel):
    items: list[SkillEvidenceResponse]
    limit: int
    offset: int
    has_more: bool
