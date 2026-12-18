"""Learner-skill state API response contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class LearnerSkillStateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    learner_id: UUID
    skill_id: UUID
    skill_code: str

    total_evidence_count: int
    correct_evidence_count: int
    independent_evidence_count: int
    independent_correct_count: int

    eligible_opportunity_count: int
    current_correct_streak: int

    criterion_attained_at: datetime | None
    criterion_attained_opportunity: int | None
    last_evidence_at: datetime | None

    revision: int
    updated_at: datetime
