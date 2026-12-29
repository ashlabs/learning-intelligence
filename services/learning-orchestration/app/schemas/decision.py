"""Learning orchestration decision contracts."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Difficulty = Literal["foundational", "standard", "advanced"]

ActionType = Literal[
    "practice",
    "diagnostic",
    "reassessment",
    "tutoring",
    "prerequisite_practice",
    "study_resources",
    "topic_reassessment",
    "continue_question",
    "synchronize_evidence",
]


class LearningTarget(BaseModel):
    objective_id: UUID
    skill_id: UUID
    skill_code: str
    title: str
    alignment: Literal["direct", "partial"]


class SkillState(BaseModel):
    revision: int
    total_evidence_count: int
    independent_evidence_count: int
    independent_correct_count: int
    current_correct_streak: int
    criterion_attained_at: str | None = None


class PaceProbabilities(BaseModel):
    within_3: float = Field(ge=0, le=1)
    within_5: float = Field(ge=0, le=1)


class LearningPace(BaseModel):
    status: Literal["available", "not_applicable", "unavailable"]
    state_revision: int | None = None
    model_version: str | None = None
    reason: str | None = None
    probabilities: PaceProbabilities | None = None


class PresentationOutcome(BaseModel):
    presentation_id: UUID
    status: Literal["active", "completed"]
    difficulty: Difficulty
    last_grading_status: str | None = None
    last_is_correct: bool | None = None
    last_assistance_status: str | None = None
    incorrect_count: int = 0
    pending_evidence_count: int = 0
    tutor_status: Literal["active", "ready_for_answer"] | None = None


class LearningObservation(BaseModel):
    curriculum_id: UUID
    target: LearningTarget
    state: SkillState | None = None
    pace: LearningPace
    outcome: PresentationOutcome | None = None
    prerequisite: LearningTarget | None = None
    topic_targets: list[LearningTarget] = Field(default_factory=list)


class LearningAction(BaseModel):
    action_id: str
    action: ActionType
    target: LearningTarget
    difficulty: Difficulty | None = None
    rationale: str
    assessment_plan: list[LearningTarget] = Field(default_factory=list)


class ModelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str


class LearningDecision(BaseModel):
    selected: LearningAction
    candidates: list[LearningAction]
    decision_source: Literal["model", "deterministic"]
    model: str | None = None
    prediction_used: bool
