"""Read-only learner practice recap contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.assessment_attempt import AssistanceStatus, GradingStatus
from app.models.assessment_presentation import ActivityType, PresentationStatus
from app.schemas.math_item import MathItemResponse
from app.services.math_question import RenderedQuestion


class PracticeHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assessment_attempt_id: UUID
    activity_type: ActivityType
    curriculum_revision: int
    objective_id: UUID
    skill_id: UUID | None
    question_content: RenderedQuestion
    submitted_answer: MathItemResponse
    grading_status: GradingStatus
    is_correct: bool | None
    assistance_status: AssistanceStatus
    presentation_status: PresentationStatus
    submitted_at: datetime
    solution_steps: tuple[str, ...] = ()


class PracticeHistoryPage(BaseModel):
    entries: list[PracticeHistoryEntry]
    has_more: bool
