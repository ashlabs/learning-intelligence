from fractions import Fraction

import pytest

from app.services.math_engine import (
    MathExpressionError,
    evaluate_expression,
)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3", "5"),
        ("-5 + 2", "-3"),
        ("5 - (-3)", "8"),
        ("-4 * -3", "12"),
        ("-12 / 4", "-3"),
        ("1/2 + 1/3", "5/6"),
        ("3/4 - 1/2", "1/4"),
        ("(2/3) * (3/4)", "1/2"),
        ("(1/2) ÷ (3/4)", "2/3"),
        ("0.1 + 0.2", "0.3"),
        ("0.125", "1/8"),
        ("2 + 3 * 4", "14"),
        ("(2 + 3) * 4", "20"),
        ("2^3", "8"),
        ("-2^2", "-4"),
        ("(-2)^2", "4"),
        ("2^-3", "1/8"),
        ("2 × 3 − 4", "2"),
    ],
)
def test_evaluate_expression(expression, expected):
    assert evaluate_expression(expression) == Fraction(expected)


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "2 +",
        "1 / 0",
        "0^0",
        "0^-1",
        "2^13",
        "2^0.5",
        "5//2",
        "5%2",
        "x + 1",
        "sqrt(4)",
        "__import__('os')",
        "1e10",
        "9" * 100,
        "1+" * 40 + "1",
        "1" * 257,
    ],
)
def test_reject_invalid_expression(expression):
    with pytest.raises(MathExpressionError):
        evaluate_expression(expression)
