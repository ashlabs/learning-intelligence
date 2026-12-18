from fractions import Fraction

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.math_problem import MathProblem
from app.services.math_problem_solver import MathProblemError, solve_problem

adapter = TypeAdapter(MathProblem)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {"problem_type": "arithmetic", "expression": "2 + 3 * 4"},
            "14",
        ),
        (
            {
                "problem_type": "representation_conversion",
                "value": "37.5%",
                "source_format": "percent",
                "target_format": "fraction",
            },
            "3/8",
        ),
        (
            {
                "problem_type": "representation_conversion",
                "value": "3/4",
                "source_format": "fraction",
                "target_format": "percent",
            },
            "3/4",
        ),
        (
            {
                "problem_type": "linear_equation",
                "a": "3",
                "b": "5",
                "c": "20",
            },
            "5",
        ),
        (
            {
                "problem_type": "linear_equation",
                "a": "1/2",
                "b": "-3",
                "c": "4",
            },
            "14",
        ),
        (
            {
                "problem_type": "unit_conversion",
                "value": "2.5",
                "source_unit": "km",
                "target_unit": "m",
            },
            "2500",
        ),
        (
            {
                "problem_type": "unit_conversion",
                "value": "12",
                "source_unit": "in",
                "target_unit": "ft",
            },
            "1",
        ),
        (
            {
                "problem_type": "unit_conversion",
                "value": "90",
                "source_unit": "min",
                "target_unit": "h",
            },
            "3/2",
        ),
    ],
)
def test_solve_problem(payload, expected):
    problem = adapter.validate_python(payload)

    assert solve_problem(problem).value == Fraction(expected)


def test_reject_non_unique_equation():
    problem = adapter.validate_python(
        {
            "problem_type": "linear_equation",
            "a": "0",
            "b": "5",
            "c": "5",
        }
    )

    with pytest.raises(MathProblemError):
        solve_problem(problem)


def test_reject_incompatible_units():
    problem = adapter.validate_python(
        {
            "problem_type": "unit_conversion",
            "value": "5",
            "source_unit": "kg",
            "target_unit": "m",
        }
    )

    with pytest.raises(MathProblemError):
        solve_problem(problem)


def test_reject_invalid_representation():
    problem = adapter.validate_python(
        {
            "problem_type": "representation_conversion",
            "value": "3/4",
            "source_format": "decimal",
            "target_format": "percent",
        }
    )

    with pytest.raises(MathProblemError):
        solve_problem(problem)


def test_reject_unrecognized_problem_type():
    with pytest.raises(ValidationError):
        adapter.validate_python({"problem_type": "unknown"})


def test_reject_predefined_answer_in_problem():
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {
                "problem_type": "arithmetic",
                "expression": "2 + 3",
                "answer": "10",
            }
        )
