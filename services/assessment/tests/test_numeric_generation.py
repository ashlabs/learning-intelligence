import pytest
from pydantic import ValidationError

from app.llm.provider import LLMOutputError
from app.schemas.math_response import MathResponse
from app.schemas.question_generation import (
    NumericArithmeticProposal,
    NumericEquationProposal,
    NumericUnitConversionProposal,
)
from app.services.math_difficulty import classify_math_difficulty
from app.services.math_verification import MathVerificationEngine
from app.services.question_generation import normalize_numeric_proposal


@pytest.mark.parametrize(
    ("skill", "schema", "problem", "answer", "unit"),
    [
        (
            "MATH-002",
            NumericEquationProposal,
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
            "MATH-007",
            NumericArithmeticProposal,
            {
                "problem_type": "arithmetic",
                "expression": "(2+3)*4-1",
            },
            "19",
            None,
        ),
        (
            "MATH-008",
            NumericUnitConversionProposal,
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
def test_numeric_proposal(skill, schema, problem, answer, unit):
    proposal = schema.model_validate(
        {
            "problem": problem,
            "proposed_answer": answer,
            "answer_unit": unit,
            "target_concept": "Test concept",
            "source_aliases": ["S1"],
        }
    )

    candidate = normalize_numeric_proposal(proposal).candidate

    assert candidate.question_type == "numeric"
    assert not candidate.choices
    assert not candidate.rules.allow_expression

    assert MathVerificationEngine().verify_item(candidate).status == "validated"
    assert classify_math_difficulty(candidate, skill).value == "standard"


def test_wrong_model_answer_replaced_without_weakening_verification():
    proposal = NumericEquationProposal.model_validate(
        {
            "problem": {
                "problem_type": "linear_equation",
                "a": "3",
                "b": "5",
                "c": "20",
            },
            "proposed_answer": "6",
            "target_concept": "Solving equations",
            "source_aliases": [],
        }
    )

    candidate = normalize_numeric_proposal(proposal).candidate

    assert candidate.proposed_answer == MathResponse(value="5")
    verifier = MathVerificationEngine()
    assert verifier.verify_item(candidate).status == "validated"
    incorrect_key = candidate.model_copy(update={"proposed_answer": MathResponse(value="6")})
    assert verifier.verify_item(incorrect_key).status == "rejected"


def test_unsolvable_problem_remains_rejected():
    proposal = NumericEquationProposal.model_validate(
        {
            "problem": {
                "problem_type": "linear_equation",
                "a": "0",
                "b": "5",
                "c": "20",
            },
            "target_concept": "Solving equations",
            "source_aliases": [],
        }
    )
    with pytest.raises(LLMOutputError, match="cannot produce a valid answer"):
        normalize_numeric_proposal(proposal)


def test_numeric_schema_rejects_choice_fields():
    with pytest.raises(ValidationError):
        NumericArithmeticProposal.model_validate(
            {
                "problem": {
                    "problem_type": "arithmetic",
                    "expression": "2+3",
                },
                "proposed_answer": "5",
                "target_concept": "Addition",
                "source_aliases": [],
                "choices": [],
            }
        )
