import pytest

from app.models.assessment_item import ItemDifficulty
from app.schemas.math_item import MathItemCandidate
from app.services.math_difficulty import (
    DifficultyError,
    classify_math_difficulty,
)
from app.services.math_verification import MathVerificationEngine

F = ItemDifficulty.FOUNDATIONAL
S = ItemDifficulty.STANDARD
A = ItemDifficulty.ADVANCED


def candidate(problem, answer, rules=None, unit=None):
    return MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": problem,
            "proposed_answer": {
                "value": answer,
                "unit": unit,
            },
            "rules": rules or {},
        }
    )


def arithmetic(expression, answer):
    return candidate(
        {
            "problem_type": "arithmetic",
            "expression": expression,
        },
        answer,
    )


def assert_classification(item, skill_code, difficulty):
    assert MathVerificationEngine().verify_item(item).status == "validated"
    assert classify_math_difficulty(item, skill_code) == difficulty


@pytest.mark.parametrize(
    ("skill_code", "expression", "answer", "difficulty"),
    [
        ("MATH-003", "4+3", "7", F),
        ("MATH-003", "4-(-3)", "7", S),
        ("MATH-003", "-8+3-6", "-11", A),
        ("MATH-004", "1/5+2/5", "3/5", F),
        ("MATH-004", "2/3+1/4", "11/12", S),
        ("MATH-004", "5/6-1/4+2/3", "5/4", A),
        ("MATH-005", "6*4", "24", F),
        ("MATH-005", "-24/(-6)", "4", S),
        ("MATH-005", "-3*4/(-2)", "6", A),
        ("MATH-006", "(1/3)*(1/4)", "1/12", F),
        ("MATH-006", "(2/3)/(5/8)", "16/15", S),
        ("MATH-006", "(2/3)*(3/5)/(4/5)", "1/2", A),
        ("MATH-007", "2+3*4", "14", F),
        ("MATH-007", "(2+3)*4-1", "19", S),
        ("MATH-007", "2+(3+4)^2/7", "9", A),
    ],
)
def test_arithmetic_difficulty(skill_code, expression, answer, difficulty):
    assert_classification(
        arithmetic(expression, answer),
        skill_code,
        difficulty,
    )


@pytest.mark.parametrize(
    ("value", "source", "answer", "rules", "difficulty"),
    [
        ("0.35", "decimal", "35%", {}, F),
        ("3/8", "fraction", "37.5%", {}, S),
        ("2/7", "fraction", "28.57%", {"rounding_places": 2}, A),
    ],
)
def test_representation_difficulty(value, source, answer, rules, difficulty):
    item = candidate(
        {
            "problem_type": "representation_conversion",
            "value": value,
            "source_format": source,
            "target_format": "percent",
        },
        answer,
        rules,
    )

    assert_classification(item, "MATH-001", difficulty)


@pytest.mark.parametrize(
    ("a", "b", "c", "answer", "difficulty"),
    [
        ("1", "4", "9", "5", F),
        ("2", "3", "11", "4", S),
        ("2/3", "-1", "5", "9", A),
    ],
)
def test_equation_difficulty(a, b, c, answer, difficulty):
    item = candidate(
        {
            "problem_type": "linear_equation",
            "a": a,
            "b": b,
            "c": c,
        },
        answer,
    )

    assert_classification(item, "MATH-002", difficulty)


@pytest.mark.parametrize(
    ("value", "source", "target", "answer", "difficulty"),
    [
        ("2", "m", "cm", "200", F),
        ("1.5", "h", "min", "90", S),
        ("5", "in", "cm", "12.7", A),
    ],
)
def test_unit_conversion_difficulty(value, source, target, answer, difficulty):
    item = candidate(
        {
            "problem_type": "unit_conversion",
            "value": value,
            "source_unit": source,
            "target_unit": target,
        },
        answer,
        unit=target,
    )

    assert_classification(item, "MATH-008", difficulty)


@pytest.mark.parametrize(
    ("skill_code", "expression", "answer"),
    [
        ("MATH-003", "1.5+2", "3.5"),
        ("MATH-003", "2*3", "6"),
        ("MATH-004", "2+3", "5"),
        ("MATH-005", "5/2", "5/2"),
        ("MATH-006", "2*3", "6"),
        ("MATH-006", "3/4", "3/4"),
        ("MATH-007", "2+3", "5"),
        ("MATH-001", "2+3", "5"),
        ("MATH-999", "2+3", "5"),
    ],
)
def test_incompatible_problem_rejected(skill_code, expression, answer):
    item = arithmetic(expression, answer)

    assert MathVerificationEngine().verify_item(item).status == "validated"

    with pytest.raises(DifficultyError):
        classify_math_difficulty(item, skill_code)
