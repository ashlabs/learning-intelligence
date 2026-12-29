"""Learner-facing assessment presentation contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.models.assessment_item import ItemDifficulty, ItemQuestionType
from app.models.assessment_presentation import ActivityType, PresentationStatus
from app.services.math_question import RenderedQuestion


class AssessmentPresentationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    curriculum_revision: int = Field(ge=0, strict=True)
    objective_id: UUID
    skill_id: UUID | None = None
    difficulty: ItemDifficulty
    activity_type: ActivityType = ActivityType.PRACTICE
    allow_repeat: StrictBool = False

    @model_validator(mode="after")
    def validate_diagnostic_freshness(self):
        if self.activity_type == ActivityType.DIAGNOSTIC:
            if self.allow_repeat:
                raise ValueError("Diagnostic questions must be fresh")
            if self.skill_id is None:
                raise ValueError("Diagnostic questions require an approved skill mapping")
        return self


class AssessmentPresentationResponse(BaseModel):
    """Learner-safe representation without internal answer data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    presentation_id: UUID
    learner_id: UUID
    context_id: UUID
    curriculum_association_id: UUID

    item_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    skill_id: UUID | None

    activity_type: ActivityType
    difficulty: ItemDifficulty
    question_type: ItemQuestionType
    status: PresentationStatus

    question_content: RenderedQuestion

    created_at: datetime
    completed_at: datetime | None
