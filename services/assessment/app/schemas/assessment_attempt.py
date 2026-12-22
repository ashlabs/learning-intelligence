"""Assessment response submission contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.assessment_attempt import (
    AssistanceStatus,
    EvidenceStatus,
    GradingStatus,
)
from app.schemas.math_item import MathItemResponse


class AssessmentAttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assessment_attempt_id: UUID
    answer: MathItemResponse


class AssessmentAttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    assessment_attempt_id: UUID
    presentation_id: UUID
    item_id: UUID

    submitted_answer: MathItemResponse

    assistance_status: AssistanceStatus
    grading_status: GradingStatus
    grading_reason: str
    is_correct: bool | None

    evidence_status: EvidenceStatus
    evidence_error_code: str | None = None
    interaction_id: UUID | None

    submitted_at: datetime
