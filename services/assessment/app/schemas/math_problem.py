"""Structured mathematical problem specifications."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MathText = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=256,
        strip_whitespace=True,
        strict=True,
    ),
]

NumberFormat = Literal["fraction", "decimal", "percent"]


class ProblemBase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ArithmeticProblem(ProblemBase):
    problem_type: Literal["arithmetic"]
    expression: MathText


class RepresentationConversionProblem(ProblemBase):
    problem_type: Literal["representation_conversion"]
    value: MathText
    source_format: NumberFormat
    target_format: NumberFormat


class LinearEquationProblem(ProblemBase):
    """An equation of the form ax + b = c."""

    problem_type: Literal["linear_equation"]
    a: MathText
    b: MathText
    c: MathText


class UnitConversionProblem(ProblemBase):
    problem_type: Literal["unit_conversion"]
    value: MathText
    source_unit: MathText
    target_unit: MathText


MathProblem = Annotated[
    ArithmeticProblem
    | RepresentationConversionProblem
    | LinearEquationProblem
    | UnitConversionProblem,
    Field(discriminator="problem_type"),
]
