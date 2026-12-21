import pytest

from app.models.assistance_event import AssistanceType
from app.schemas.math_item import MathItemCandidate
from app.services.math_tutoring import (
    ASSISTANCE_STAGES,
    TutoringUnavailableError,
    render_math_assistance,
)


def candidate(problem, answer, unit=None, rules=None):
    return MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": problem,
            "rules": rules or {},
            "proposed_answer": {"value": answer, "unit": unit},
        }
    )


@pytest.mark.parametrize(
    ("skill", "problem", "answer", "unit"),
    [
        (
            "MATH-004",
            {
                "problem_type": "arithmetic",
                "expression": "2/3+1/4",
            },
            "11/12",
            None,
        ),
        (
            "MATH-002",
            {
                "problem_type": "linear_equation",
                "a": "3",
                "b": "5",
                "c": "20",
            },
            "5",
            None,
        ),
        (
            "MATH-001",
            {
                "problem_type": "representation_conversion",
                "value": "3/16",
                "source_format": "fraction",
                "target_format": "decimal",
            },
            "0.1875",
            None,
        ),
        (
            "MATH-008",
            {
                "problem_type": "unit_conversion",
                "value": "1.5",
                "source_unit": "m",
                "target_unit": "cm",
            },
            "150",
            "cm",
        ),
    ],
)
def test_progressive_assistance(skill, problem, answer, unit):
    item = candidate(problem, answer, unit)

    for stage in ASSISTANCE_STAGES[:-1]:
        guidance = render_math_assistance(item, skill, stage)

        assert guidance.message
        assert not guidance.reveals_solution
        assert not guidance.steps

    worked = render_math_assistance(
        item,
        skill,
        AssistanceType.WORKED_EXPLANATION,
    )

    assert worked.reveals_solution
    assert answer in worked.steps[-1]


def test_rounded_representation_explanation():
    item = candidate(
        {
            "problem_type": "representation_conversion",
            "value": "1/3",
            "source_format": "fraction",
            "target_format": "decimal",
        },
        "0.33",
        rules={"rounding_places": 2},
    )

    worked = render_math_assistance(
        item,
        "MATH-001",
        AssistanceType.WORKED_EXPLANATION,
    )

    assert "Round to 2 decimal places." in worked.steps
    assert worked.steps[-1] == "Answer: 0.33"


def test_incorrect_candidate_cannot_produce_assistance():
    item = candidate(
        {
            "problem_type": "arithmetic",
            "expression": "2+3",
        },
        "6",
    )

    with pytest.raises(
        TutoringUnavailableError,
        match="Question must be verified",
    ):
        render_math_assistance(
            item,
            "MATH-003",
            AssistanceType.GUIDING_QUESTION,
        )


def test_multiple_choice_explanation():
    item = MathItemCandidate.model_validate(
        {
            "question_type": "multiple_choice",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "2+3",
            },
            "choices": [
                {"choice_id": "A", "response": {"value": "4"}},
                {"choice_id": "B", "response": {"value": "5"}},
            ],
            "proposed_correct_choice_id": "B",
        }
    )

    worked = render_math_assistance(
        item,
        "MATH-003",
        AssistanceType.WORKED_EXPLANATION,
    )

    assert worked.reveals_solution
    assert worked.steps[-1] == "Correct choice: B (5)"
