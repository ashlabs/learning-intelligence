"""Mathematical assessment item candidates and response formats."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.math_problem import MathProblem
from app.schemas.math_response import AnswerRules, MathResponse

ChoiceId = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=16,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    choice_id: ChoiceId
    response: MathResponse


class ChoiceSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    choice_id: ChoiceId


class MathItemCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question_type: Literal[
        "numeric",
        "mathematical_expression",
        "multiple_choice",
    ]

    problem: MathProblem
    rules: AnswerRules = Field(default_factory=AnswerRules)
    proposed_answer: MathResponse | None = None
    choices: tuple[Choice, ...] = Field(default=(), max_length=6)
    proposed_correct_choice_id: ChoiceId | None = None

    @model_validator(mode="after")
    def validate_question_format(self) -> Self:
        if self.question_type == "multiple_choice":
            if len(self.choices) < 2:
                raise ValueError("At least two choices are required")

            identifiers = {choice.choice_id for choice in self.choices}

            if len(identifiers) != len(self.choices):
                raise ValueError("Duplicate choice identifiers")

            if self.proposed_correct_choice_id not in identifiers:
                raise ValueError("Invalid proposed correct choice")

            if self.proposed_answer is not None:
                raise ValueError("Multiple choice requires a choice identifier")

        else:
            if self.proposed_answer is None:
                raise ValueError("Proposed answer is required")

            if self.choices or self.proposed_correct_choice_id is not None:
                raise ValueError("Unexpected multiple choice fields")

            if self.question_type == "numeric" and self.rules.allow_expression:
                raise ValueError("Numeric responses cannot allow expressions")

        return self


MathItemResponse = MathResponse | ChoiceSelection
