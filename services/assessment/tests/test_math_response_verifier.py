import pytest

from app.schemas.math_problem import (
    ArithmeticProblem,
    RepresentationConversionProblem,
    UnitConversionProblem,
)
from app.schemas.math_response import AnswerRules, MathResponse
from app.services.math_response_verifier import derive_math_response, grade_response


@pytest.mark.parametrize(
    ("expression", "answer", "rules", "status", "correct"),
    [
        ("1/2", "2/4", {}, "verified", True),
        ("1/2", "0.5", {}, "verified", True),
        ("1/2", "50%", {}, "verified", True),
        ("1/2", "1/3", {}, "verified", False),
        ("1/2", "50%", {"required_format": "fraction"}, "verified", False),
        (
            "1/2",
            "2/4",
            {"required_format": "fraction", "require_simplified_fraction": True},
            "verified",
            False,
        ),
        (
            "1/2",
            "1/2",
            {"required_format": "fraction", "require_simplified_fraction": True},
            "verified",
            True,
        ),
        ("1/2", "0.50", {"required_format": "decimal"}, "verified", True),
        ("1/2", "0.5 + 0", {}, "invalid", None),
        ("1/2", "1/4+1/4", {"allow_expression": True}, "verified", True),
        ("1/3", "0.33", {"rounding_places": 2}, "verified", True),
        ("1/3", "0.33", {}, "verified", False),
        ("2.345", "2.35", {"rounding_places": 2}, "verified", True),
        ("-2.345", "-2.35", {"rounding_places": 2}, "verified", True),
        ("1/0", "0", {}, "unverifiable", None),
        ("1/2", "1/0", {}, "invalid", None),
        ("2", "2.0", {"required_format": "integer"}, "verified", False),
        ("2", "2", {"required_format": "decimal"}, "verified", True),
    ],
)
def test_grade_response(expression, answer, rules, status, correct):
    problem = ArithmeticProblem(
        problem_type="arithmetic",
        expression=expression,
    )

    result = grade_response(
        problem,
        MathResponse(value=answer),
        AnswerRules(**rules),
    )

    assert result.status == status
    assert result.is_correct is correct


@pytest.mark.parametrize(
    ("answer", "correct"),
    [
        ("75%", True),
        ("3/4", False),
        ("75", False),
    ],
)
def test_percentage_conversion(answer, correct):
    problem = RepresentationConversionProblem(
        problem_type="representation_conversion",
        value="3/4",
        source_format="fraction",
        target_format="percent",
    )

    result = grade_response(
        problem,
        MathResponse(value=answer),
        AnswerRules(),
    )

    assert result.is_correct is correct


@pytest.mark.parametrize(
    ("value", "unit", "status", "correct"),
    [
        ("2500", "m", "verified", True),
        ("2500", "cm", "verified", False),
        ("2500", None, "verified", False),
        ("2500", "unknown", "invalid", None),
    ],
)
def test_unit_conversion(value, unit, status, correct):
    problem = UnitConversionProblem(
        problem_type="unit_conversion",
        value="2.5",
        source_unit="km",
        target_unit="m",
    )

    result = grade_response(
        problem,
        MathResponse(value=value, unit=unit),
        AnswerRules(),
    )

    assert result.status == status
    assert result.is_correct is correct


def test_conflicting_answer_format():
    problem = RepresentationConversionProblem(
        problem_type="representation_conversion",
        value="1/2",
        source_format="fraction",
        target_format="percent",
    )

    result = grade_response(
        problem,
        MathResponse(value="0.5"),
        AnswerRules(required_format="decimal"),
    )

    assert result.status == "unverifiable"
    assert result.is_correct is None


@pytest.mark.parametrize(
    ("problem", "rules", "answer"),
    [
        (
            ArithmeticProblem(problem_type="arithmetic", expression="6/8"),
            AnswerRules(required_format="fraction", require_simplified_fraction=True),
            MathResponse(value="3/4"),
        ),
        (
            ArithmeticProblem(problem_type="arithmetic", expression="-2.345"),
            AnswerRules(rounding_places=2),
            MathResponse(value="-2.35"),
        ),
        (
            RepresentationConversionProblem(
                problem_type="representation_conversion",
                value="1/3",
                source_format="fraction",
                target_format="percent",
            ),
            AnswerRules(rounding_places=2),
            MathResponse(value="33.33%"),
        ),
        (
            UnitConversionProblem(
                problem_type="unit_conversion", value="1.5", source_unit="m", target_unit="cm"
            ),
            AnswerRules(),
            MathResponse(value="150", unit="cm"),
        ),
    ],
)
def test_derive_math_response(problem, rules, answer):
    derived = derive_math_response(problem, rules)
    assert derived == answer
    assert grade_response(problem, derived, rules).is_correct is True
