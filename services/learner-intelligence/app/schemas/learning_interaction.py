"""Trusted assessment outcome submission contracts."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
)

from app.models.learning_interaction import ActivityType, AssistanceStatus


class VerifiedSkillOutcomeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: UUID
    is_correct: StrictBool


class LearningInteractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_attempt_id: UUID
    learner_id: UUID
    context_id: UUID
    curriculum_association_id: UUID
    curriculum_id: UUID
    curriculum_revision: Annotated[int, Field(ge=0, strict=True)]
    objective_id: UUID
    item_id: UUID

    activity_type: ActivityType
    grading_verified: Literal[True]
    is_correct: StrictBool
    assistance_status: AssistanceStatus
    occurred_at: AwareDatetime

    skill_outcomes: list[VerifiedSkillOutcomeRequest]


class LearningInteractionResponse(BaseModel):
    interaction_id: UUID
    assessment_attempt_id: UUID
    recorded_at: datetime
    attributed_skill_count: int
