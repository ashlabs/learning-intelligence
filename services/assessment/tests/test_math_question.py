import pytest

from app.schemas.math_item import MathItemCandidate
from app.schemas.math_problem import ArithmeticProblem
from app.services.math_problem_solver import MathProblemError
from app.services.math_question import (
    math_problem_signature,
    render_math_question,
)


def arithmetic(expression):
    return ArithmeticProblem(
        problem_type="arithmetic",
        expression=expression,
    )


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("2+3", "3 + 2"),
        ("2 × (3+4)", "(4+3)*2"),
        ("0.50+2", "2+0.5"),
        ("(2+3)", "2+3"),
    ],
)
def test_equivalent_signatures(left, right):
    assert math_problem_signature(arithmetic(left)) == math_problem_signature(arithmetic(right))


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("2+3", "1+4"),
        ("2-3", "3-2"),
        ("2+3*4", "(2+3)*4"),
        ("0.10000000000000001", "0.10000000000000002"),
    ],
)
def test_distinct_signatures(left, right):
    assert math_problem_signature(arithmetic(left)) != math_problem_signature(arithmetic(right))


@pytest.mark.parametrize(
    ("problem", "answer", "expected_prompt"),
    [
        (
            {
                "problem_type": "arithmetic",
                "expression": "2+3",
            },
            {"value": "5"},
            "Evaluate: 2+3",
        ),
        (
            {
                "problem_type": "linear_equation",
                "a": "2",
                "b": "3",
                "c": "9",
            },
            {"value": "3"},
            "Solve for x: (2) × x + (3) = 9",
        ),
        (
            {
                "problem_type": "representation_conversion",
                "value": "0.25",
                "source_format": "decimal",
                "target_format": "percent",
            },
            {"value": "25%"},
            "Convert 0.25 to percent.",
        ),
        (
            {
                "problem_type": "unit_conversion",
                "value": "2",
                "source_unit": "m",
                "target_unit": "cm",
            },
            {"value": "200", "unit": "cm"},
            "Convert 2 m to cm.",
        ),
    ],
)
def test_render_supported_problems(problem, answer, expected_prompt):
    candidate = MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": problem,
            "proposed_answer": answer,
        }
    )

    question = render_math_question(candidate)

    assert question.prompt == expected_prompt
    assert question.choices == ()
    assert "proposed_answer" not in question.model_dump()
    assert question.required_unit == answer.get("unit")


def test_multiple_choice_answer_not_exposed():
    candidate = MathItemCandidate.model_validate(
        {
            "question_type": "multiple_choice",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "2+3",
            },
            "choices": [
                {"choice_id": "A", "response": {"value": "4"}},
                {"choice_id": "B", "response": {"value": "5"}},
                {"choice_id": "C", "response": {"value": "6"}},
            ],
            "proposed_correct_choice_id": "B",
        }
    )

    question = render_math_question(candidate)

    assert len(question.choices) == 3

    payload = question.model_dump()

    assert "proposed_correct_choice_id" not in payload

    for choice in payload["choices"]:
        assert set(choice) == {"choice_id", "text"}


def test_invalid_candidate_cannot_be_rendered():
    candidate = MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "2+3",
            },
            "proposed_answer": {"value": "6"},
        }
    )

    with pytest.raises(MathProblemError):
        render_math_question(candidate)


def test_invalid_problem_cannot_be_signed():
    with pytest.raises(MathProblemError):
        math_problem_signature(arithmetic("2/0"))


def test_rounding_instructions():
    candidate = MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "1/3",
            },
            "proposed_answer": {"value": "0.33"},
            "rules": {"rounding_places": 2},
        }
    )

    question = render_math_question(candidate)

    assert "Round to 2 decimal places." in question.instructions
