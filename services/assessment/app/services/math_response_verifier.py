"""Deterministic grading of mathematical responses."""

from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from math import gcd

from app.schemas.math_problem import MathProblem
from app.schemas.math_response import AnswerFormat, AnswerRules, MathResponse
from app.services.math_engine import (
    MAX_VALUE_BITS,
    MathExpressionError,
    evaluate_expression,
)
from app.services.math_problem_solver import (
    DECIMAL_LITERAL,
    FRACTION_LITERAL,
    UNIT_FACTORS,
    MathProblemError,
    parse_rational,
    parse_representation,
    solve_problem,
)
from app.services.verification import GradeResult


def parse_response_value(
    value: str,
    allow_expression: bool,
) -> tuple[Fraction, str]:
    value = value.strip().replace("−", "-")

    if value.endswith("%"):
        return parse_representation(value, "percent"), "percent"

    if FRACTION_LITERAL.fullmatch(value):
        return parse_rational(value), "fraction"

    if DECIMAL_LITERAL.fullmatch(value):
        representation = "decimal" if "." in value else "integer"
        return parse_rational(value), representation

    if allow_expression:
        return evaluate_expression(value), "expression"

    raise MathProblemError("Invalid response format")


def _matches_format(
    actual: str,
    required: AnswerFormat | None,
) -> bool:
    if required is None:
        return True

    if required == "decimal":
        return actual in {"integer", "decimal"}

    return actual == required


def _is_simplified_fraction(value: str) -> bool:
    numerator, denominator = map(int, value.replace("−", "-").split("/"))

    return denominator > 0 and gcd(abs(numerator), denominator) == 1


def _round_answer(
    value: Fraction,
    places: int,
    representation: AnswerFormat,
) -> Fraction:
    if representation == "percent":
        value *= 100

    with localcontext() as context:
        context.prec = 2 * MAX_VALUE_BITS + 20

        decimal_value = Decimal(value.numerator) / Decimal(value.denominator)
        quantum = Decimal(1).scaleb(-places)

        rounded = decimal_value.quantize(
            quantum,
            rounding=ROUND_HALF_UP,
        )

    result = Fraction(rounded)

    return result / 100 if representation == "percent" else result


def grade_response(
    problem: MathProblem,
    response: MathResponse,
    rules: AnswerRules,
) -> GradeResult:
    """Grade a learner response using an independently solved answer."""
    try:
        solved = solve_problem(problem)
    except MathProblemError, MathExpressionError:
        return GradeResult("unverifiable", None, "invalid_problem")

    if (
        solved.required_format is not None
        and rules.required_format is not None
        and solved.required_format != rules.required_format
    ):
        return GradeResult("unverifiable", None, "conflicting_format")

    required_format = solved.required_format or rules.required_format

    if rules.require_simplified_fraction and required_format != "fraction":
        return GradeResult("unverifiable", None, "invalid_grading_rules")

    expected = solved.value

    if rules.rounding_places is not None:
        required_format = required_format or "decimal"

        if required_format not in {"decimal", "percent"}:
            return GradeResult("unverifiable", None, "invalid_rounding_rules")

        expected = _round_answer(
            expected,
            rules.rounding_places,
            required_format,
        )

    try:
        actual, actual_format = parse_response_value(
            response.value,
            rules.allow_expression,
        )
    except MathProblemError, MathExpressionError:
        return GradeResult("invalid", None, "invalid_response")

    if response.unit is not None and response.unit not in UNIT_FACTORS:
        return GradeResult("invalid", None, "unsupported_unit")

    if response.unit != solved.unit:
        return GradeResult("verified", False, "incorrect_unit")

    if not _matches_format(actual_format, required_format):
        return GradeResult("verified", False, "incorrect_format")

    if rules.require_simplified_fraction and not _is_simplified_fraction(response.value):
        return GradeResult("verified", False, "unsimplified_fraction")

    if actual != expected:
        return GradeResult("verified", False, "incorrect_value")

    return GradeResult("verified", True, "correct")
