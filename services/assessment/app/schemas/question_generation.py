"""Question generation requests and trusted input snapshots."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.integrations.curriculum_grounding import GroundingExcerpt
from app.models.assessment_item import ItemDifficulty, ItemQuestionType
from app.models.generation_job import GenerationJobStatus
from app.schemas.math_item import MathItemCandidate
from app.schemas.math_problem import (
    ArithmeticProblem,
    LinearEquationProblem,
    MathProblem,
    MathText,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.schemas.math_response import AnswerFormat
from app.services.item_admission import ResolvedAssessmentScope


class AssessmentGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    curriculum_id: UUID
    curriculum_revision: int = Field(ge=0, strict=True)
    objective_id: UUID
    skill_id: UUID | None = None
    difficulty: ItemDifficulty
    question_type: ItemQuestionType


class QuestionGenerationSnapshot(BaseModel):
    """Authorized generation input without delegated credentials."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request: AssessmentGenerationRequest
    subject: str
    skill_code: str
    alignment_type: Literal["direct", "partial"]

    objective_title: str
    objective_description: str
    success_criteria: tuple[str, ...]

    excerpts: tuple[GroundingExcerpt, ...]

    def resolved_scope(self) -> ResolvedAssessmentScope:
        return ResolvedAssessmentScope(
            curriculum_id=self.request.curriculum_id,
            curriculum_revision=self.request.curriculum_revision,
            objective_id=self.request.objective_id,
            curriculum_status="approved",
            subject=self.subject,
            skill_id=self.request.skill_id,
            alignment_type=self.alignment_type,
            classification_skill_code=self.skill_code,
            source_references=frozenset(excerpt.reference for excerpt in self.excerpts),
        )


class QuestionProposal(BaseModel):
    """Untrusted structured candidate returned by the LLM."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate: MathItemCandidate
    target_concept: str = Field(min_length=1, max_length=250)
    source_aliases: tuple[str, ...] = Field(max_length=32)


class GenerationJobResponse(BaseModel):
    """Authorized generation job status."""

    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    skill_id: UUID

    difficulty: ItemDifficulty
    question_type: ItemQuestionType
    status: GenerationJobStatus

    attempt_count: int
    max_attempts: int
    attempt_diagnostics: list[dict]

    result_item_id: UUID | None
    error_code: str | None

    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ArithmeticCandidate(MathItemCandidate):
    problem: ArithmeticProblem


class RepresentationCandidate(MathItemCandidate):
    problem: RepresentationConversionProblem


class EquationCandidate(MathItemCandidate):
    problem: LinearEquationProblem


class UnitConversionCandidate(MathItemCandidate):
    problem: UnitConversionProblem


class ArithmeticQuestionProposal(QuestionProposal):
    candidate: ArithmeticCandidate


class RepresentationQuestionProposal(QuestionProposal):
    candidate: RepresentationCandidate


class EquationQuestionProposal(QuestionProposal):
    candidate: EquationCandidate


class UnitConversionQuestionProposal(QuestionProposal):
    candidate: UnitConversionCandidate


class NumericQuestionProposal(BaseModel):
    """Format-specific proposal without multiple-choice fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    problem: MathProblem
    proposed_answer: MathText | None = None
    answer_unit: MathText | None = None

    required_format: AnswerFormat | None = None
    rounding_places: int | None = Field(
        default=None,
        ge=0,
        le=6,
        strict=True,
    )
    require_simplified_fraction: StrictBool = False

    target_concept: str = Field(min_length=1, max_length=250)
    source_aliases: tuple[str, ...] = Field(max_length=32)


class NumericArithmeticProposal(NumericQuestionProposal):
    problem: ArithmeticProblem


class NumericEquationProposal(NumericQuestionProposal):
    problem: LinearEquationProblem


class NumericRepresentationProposal(NumericQuestionProposal):
    problem: RepresentationConversionProblem


class NumericUnitConversionProposal(NumericQuestionProposal):
    problem: UnitConversionProblem


class StandardNumericParameters(BaseModel):
    """Bounded parameters for a canonical standard-difficulty problem."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    magnitude_a: int = Field(ge=1, le=20, strict=True)
    magnitude_b: int = Field(ge=1, le=20, strict=True)
    variant: int = Field(ge=1, le=4, strict=True)


class StandardFractionProposal(BaseModel):
    """Unambiguous fraction conversion proposal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    numerator: int = Field(gt=0, lt=32, strict=True)
    denominator: Literal[8, 16, 32]
    target_format: Literal["decimal", "percent"]
    target_concept: str = Field(min_length=1, max_length=250)
    source_aliases: tuple[str, ...] = Field(max_length=32)

    @model_validator(mode="after")
    def validate_fraction(self) -> Self:
        if self.numerator >= self.denominator:
            raise ValueError("Expected a proper fraction")

        if self.numerator % 2 == 0:
            raise ValueError("Expected an odd numerator")

        return self


class StandardFractionAnswerProposal(StandardFractionProposal):
    proposed_answer: MathText | None = None


class StandardFractionChoiceProposal(StandardFractionProposal):
    choices: tuple[MathText, ...] = Field(
        min_length=2,
        max_length=6,
    )

    correct_choice_index: int = Field(
        ge=0,
        le=5,
        strict=True,
    )

    @model_validator(mode="after")
    def validate_choice(self) -> Self:
        if self.correct_choice_index >= len(self.choices):
            raise ValueError("Invalid correct choice index")

        return self
