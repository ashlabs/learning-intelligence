"""Mathematical response and grading rule contracts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.schemas.math_problem import MathText

AnswerFormat = Literal["integer", "fraction", "decimal", "percent"]


class AnswerRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    required_format: AnswerFormat | None = None
    rounding_places: Annotated[int, Field(ge=0, le=6, strict=True)] | None = None
    require_simplified_fraction: StrictBool = False
    allow_expression: StrictBool = False


class MathResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    value: MathText
    unit: MathText | None = None
