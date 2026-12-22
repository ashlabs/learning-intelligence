import pytest
from pydantic import ValidationError

from app.schemas.math_item import ChoiceSelection, MathItemCandidate
from app.schemas.math_response import MathResponse
from app.services.math_verification import MathVerificationEngine

engine = MathVerificationEngine()


def numeric_candidate(answer="3"):
    return MathItemCandidate.model_validate(
        {
            "question_type": "numeric",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "1 + 2",
            },
            "proposed_answer": {"value": answer},
        }
    )


def multiple_choice_candidate(values=("1", "3", "4"), correct_id="B"):
    return MathItemCandidate.model_validate(
        {
            "question_type": "multiple_choice",
            "problem": {
                "problem_type": "arithmetic",
                "expression": "1 + 2",
            },
            "choices": [
                {
                    "choice_id": chr(65 + index),
                    "response": {"value": value},
                }
                for index, value in enumerate(values)
            ],
            "proposed_correct_choice_id": correct_id,
        }
    )


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ("3", "validated"),
        ("6/2", "validated"),
        ("4", "rejected"),
    ],
)
def test_numeric_admission(answer, status):
    assert engine.verify_item(numeric_candidate(answer)).status == status


@pytest.mark.parametrize(
    ("choice_id", "status", "correct"),
    [
        ("B", "verified", True),
        ("A", "verified", False),
        ("Z", "invalid", None),
    ],
)
def test_multiple_choice_grading(choice_id, status, correct):
    result = engine.grade(
        multiple_choice_candidate(),
        ChoiceSelection(choice_id=choice_id),
    )

    assert result.status == status
    assert result.is_correct is correct


@pytest.mark.parametrize(
    ("values", "correct_id"),
    [
        (("1", "3", "4"), "A"),
        (("1", "2", "4"), "B"),
        (("1", "3", "6/2"), "B"),
        (("1", "3", "2/2"), "B"),
        (("1", "3", "invalid"), "B"),
    ],
)
def test_reject_invalid_multiple_choice_items(values, correct_id):
    candidate = multiple_choice_candidate(values, correct_id)

    assert engine.verify_item(candidate).status == "rejected"


def test_numeric_grading():
    result = engine.grade(
        numeric_candidate(),
        MathResponse(value="6/2"),
    )

    assert result.is_correct is True


def test_reject_incorrect_response_type():
    result = engine.grade(
        numeric_candidate(),
        ChoiceSelection(choice_id="A"),
    )

    assert result.status == "invalid"


def test_unverified_item_cannot_be_graded():
    result = engine.grade(
        numeric_candidate(answer="4"),
        MathResponse(value="3"),
    )

    assert result.status == "unverifiable"
    assert result.is_correct is None


def test_reject_duplicate_choice_identifiers():
    payload = multiple_choice_candidate().model_dump()
    payload["choices"][1]["choice_id"] = "A"

    with pytest.raises(ValidationError):
        MathItemCandidate.model_validate(payload)


def test_reject_unknown_answer_key():
    with pytest.raises(ValidationError):
        multiple_choice_candidate(correct_id="Z")
