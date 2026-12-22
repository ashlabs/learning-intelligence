"""Deterministic solvers for structured mathematical problems."""

import re
from dataclasses import dataclass
from fractions import Fraction

from app.schemas.math_problem import (
    ArithmeticProblem,
    LinearEquationProblem,
    MathProblem,
    NumberFormat,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.services.math_engine import (
    MAX_EXPRESSION_LENGTH,
    MathExpressionError,
    bounded_value,
    evaluate_expression,
)

FRACTION_LITERAL = re.compile(r"[+-]?\d+\s*/\s*[+-]?\d+")
DECIMAL_LITERAL = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")

# Each unit maps to a dimension and an exact base-unit factor.
UNIT_FACTORS = {
    "mm": ("length", Fraction(1, 1000)),
    "cm": ("length", Fraction(1, 100)),
    "m": ("length", Fraction(1)),
    "km": ("length", Fraction(1000)),
    "in": ("length", Fraction(254, 10000)),
    "ft": ("length", Fraction(3048, 10000)),
    "yd": ("length", Fraction(9144, 10000)),
    "mi": ("length", Fraction(1609344, 1000)),
    "mg": ("mass", Fraction(1, 1000)),
    "g": ("mass", Fraction(1)),
    "kg": ("mass", Fraction(1000)),
    "mL": ("capacity", Fraction(1, 1000)),
    "L": ("capacity", Fraction(1)),
    "s": ("time", Fraction(1)),
    "min": ("time", Fraction(60)),
    "h": ("time", Fraction(3600)),
}


class MathProblemError(ValueError):
    """A mathematical problem cannot be verified."""


@dataclass(frozen=True, slots=True)
class SolvedAnswer:
    value: Fraction
    required_format: NumberFormat | None = None
    unit: str | None = None


def parse_rational(value: str) -> Fraction:
    """Parse a numeric literal without evaluating an expression."""
    if len(value) > MAX_EXPRESSION_LENGTH:
        raise MathProblemError("Numeric literal exceeds limits")

    value = value.strip()

    if FRACTION_LITERAL.fullmatch(value):
        numerator, denominator = map(int, value.split("/"))

        if denominator == 0:
            raise MathProblemError("Division by zero")

        result = Fraction(numerator, denominator)

    elif DECIMAL_LITERAL.fullmatch(value):
        result = Fraction(value)

    else:
        raise MathProblemError("Invalid numeric literal")

    return bounded_value(result)


def parse_representation(
    value: str,
    representation: NumberFormat,
) -> Fraction:
    """Normalize a value from its specified representation."""
    if representation == "fraction":
        if not FRACTION_LITERAL.fullmatch(value):
            raise MathProblemError("Expected fraction representation")

        return parse_rational(value)

    if representation == "decimal":
        if not DECIMAL_LITERAL.fullmatch(value):
            raise MathProblemError("Expected decimal representation")

        return parse_rational(value)

    if representation == "percent":
        if not value.endswith("%"):
            raise MathProblemError("Expected percentage representation")

        numeric = value[:-1].strip()

        if not DECIMAL_LITERAL.fullmatch(numeric):
            raise MathProblemError("Invalid percentage")

        return bounded_value(parse_rational(numeric) / 100)

    raise MathProblemError("Unsupported representation")


def solve_linear_equation(
    problem: LinearEquationProblem,
) -> SolvedAnswer:
    a = parse_rational(problem.a)
    b = parse_rational(problem.b)
    c = parse_rational(problem.c)

    if a == 0:
        raise MathProblemError("Equation has no unique solution")

    value = bounded_value((c - b) / a)

    if a * value + b != c:
        raise MathProblemError("Equation verification failed")

    return SolvedAnswer(value=value)


def solve_unit_conversion(
    problem: UnitConversionProblem,
) -> SolvedAnswer:
    source = UNIT_FACTORS.get(problem.source_unit)
    target = UNIT_FACTORS.get(problem.target_unit)

    if source is None or target is None:
        raise MathProblemError("Unsupported measurement unit")

    if source[0] != target[0]:
        raise MathProblemError("Incompatible measurement units")

    value = bounded_value(parse_rational(problem.value) * source[1] / target[1])

    return SolvedAnswer(value=value, unit=problem.target_unit)


def solve_problem(problem: MathProblem) -> SolvedAnswer:
    """Independently calculate the correct answer."""
    try:
        if isinstance(problem, ArithmeticProblem):
            return SolvedAnswer(
                value=evaluate_expression(problem.expression),
            )

        if isinstance(problem, RepresentationConversionProblem):
            if problem.source_format == problem.target_format:
                raise MathProblemError("Conversion formats must differ")

            return SolvedAnswer(
                value=parse_representation(
                    problem.value,
                    problem.source_format,
                ),
                required_format=problem.target_format,
            )

        if isinstance(problem, LinearEquationProblem):
            return solve_linear_equation(problem)

        if isinstance(problem, UnitConversionProblem):
            return solve_unit_conversion(problem)

        raise MathProblemError("Unsupported problem type")

    except MathExpressionError as exc:
        raise MathProblemError(str(exc)) from exc
