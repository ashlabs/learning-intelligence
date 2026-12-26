import json
from hashlib import sha256
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import AssessmentGenerationSettings
from app.integrations.curriculum_grounding import GroundingExcerpt
from app.llm.provider import GenerationResult, LLMOutputError
from app.models.assessment_item import ItemDifficulty
from app.schemas.assessment_item import SourceSegmentReference
from app.schemas.question_generation import (
    AssessmentGenerationRequest,
    NumericArithmeticProposal,
    NumericRepresentationProposal,
    QuestionGenerationSnapshot,
    RepresentationQuestionProposal,
    StandardFractionAnswerProposal,
    StandardFractionChoiceProposal,
)
from app.services.math_difficulty import classify_math_difficulty
from app.services.math_verification import MathVerificationEngine
from app.services.question_generation import QuestionGenerator, normalize_fraction_proposal


@pytest.fixture
def snapshot():
    text = "Add and subtract integers."

    return QuestionGenerationSnapshot(
        request=AssessmentGenerationRequest(
            curriculum_id=uuid4(),
            curriculum_revision=15,
            objective_id=uuid4(),
            skill_id=uuid4(),
            difficulty="foundational",
            question_type="numeric",
        ),
        subject="Mathematics",
        skill_code="MATH-003",
        alignment_type="direct",
        objective_title="Integer addition",
        objective_description=text,
        success_criteria=("Calculate sums accurately.",),
        excerpts=(
            GroundingExcerpt(
                reference=SourceSegmentReference(
                    source_id=uuid4(),
                    segment_id="page-1",
                ),
                text=text,
                content_hash=sha256(text.encode()).hexdigest(),
            ),
        ),
    )


def generator(aliases=("S1",), answer="7"):
    provider = Mock()

    provider.generate.return_value = GenerationResult(
        output=NumericArithmeticProposal.model_validate(
            {
                "problem": {
                    "problem_type": "arithmetic",
                    "expression": "4+3",
                },
                "proposed_answer": answer,
                "target_concept": "Integer addition",
                "source_aliases": aliases,
            }
        ),
        model="test-model",
        input_tokens=1000,
        output_tokens=100,
        elapsed_seconds=1.0,
        completion_reason="stop",
    )

    return QuestionGenerator(
        provider,
        AssessmentGenerationSettings(),
    ), provider


def test_grounded_proposal(snapshot):
    service, provider = generator()

    result = service.propose(snapshot, attempt=1)

    assert result.draft.candidate.problem.expression == "4+3"
    assert result.draft.source_references == (snapshot.excerpts[0].reference,)
    assert result.metadata["grounding_mode"] == "source_excerpts"
    assert result.metadata["attempt"] == 1
    assert provider.generate.call_args.args[0].response_schema is NumericArithmeticProposal
    provider.generate.assert_called_once()


@pytest.mark.parametrize(
    "aliases",
    [
        (),
        ("S99",),
        ("S1", "S1"),
    ],
)
def test_invalid_source_aliases(snapshot, aliases):
    service, _ = generator(aliases=aliases)

    with pytest.raises(LLMOutputError, match="Invalid source references"):
        service.propose(snapshot, attempt=1)


def test_objective_only_generation(snapshot):
    snapshot = snapshot.model_copy(update={"excerpts": ()})
    service, _ = generator(aliases=())

    result = service.propose(snapshot, attempt=1)

    assert result.draft.source_references == ()
    assert result.metadata["grounding_mode"] == "published_objective"


def test_corrective_attempt(snapshot):
    service, provider = generator()

    service.propose(
        snapshot,
        attempt=2,
        previous_rejection="duplicate_problem",
        seed=42,
        avoid_problems=({"problem_type": "arithmetic", "expression": "4+3"},),
    )

    request = provider.generate.call_args.args[0]

    assert request.seed == 43
    assert "duplicate_problem" in request.user_prompt
    assert json.loads(request.user_prompt)["avoid_problems"] == [
        {"problem_type": "arithmetic", "expression": "4+3"}
    ]


def test_attempt_limit(snapshot):
    service, provider = generator()

    with pytest.raises(ValueError):
        service.propose(snapshot, attempt=4)

    provider.generate.assert_not_called()


def test_model_answer_diagnostic_and_deterministic_key(snapshot):
    service, _ = generator(answer="99")

    result = service.propose(snapshot, attempt=1)

    assert result.draft.candidate.proposed_answer.value == "7"
    assert result.metadata["answer_key_source"] == "deterministic_solver"
    assert result.metadata["model_answer_evaluation"] == "incorrect_value"

    service, _ = generator(answer=None)
    result = service.propose(snapshot, attempt=1)

    assert result.draft.candidate.proposed_answer.value == "7"
    assert result.metadata["model_answer_evaluation"] == "not_provided"


def test_conversion_schema_rejects_arithmetic_prose():
    with pytest.raises(ValidationError):
        RepresentationQuestionProposal.model_validate(
            {
                "candidate": {
                    "question_type": "numeric",
                    "problem": {
                        "problem_type": "arithmetic",
                        "expression": "Convert 3/8 to a decimal.",
                    },
                    "proposed_answer": {"value": "0.375"},
                },
                "target_concept": "Fraction conversion",
                "source_aliases": ["S1"],
            }
        )


def test_incompatible_proposal_family(snapshot):
    snapshot = snapshot.model_copy(update={"skill_code": "MATH-001"})
    service, provider = generator()

    with pytest.raises(
        LLMOutputError,
        match="Invalid numeric proposal schema",
    ):
        service.propose(snapshot, attempt=1)

    request = provider.generate.call_args.args[0]

    assert request.response_schema is NumericRepresentationProposal
    assert "representation_conversion" in request.user_prompt


@pytest.mark.parametrize(
    ("numerator", "denominator"),
    [
        (0, 8),
        (2, 8),
        (9, 8),
        (1, 10),
        (0.625, 8),
    ],
)
def test_invalid_fraction_proposal(numerator, denominator):
    with pytest.raises(ValidationError):
        StandardFractionAnswerProposal(
            numerator=numerator,
            denominator=denominator,
            target_format="decimal",
            proposed_answer="0.625",
            target_concept="Fraction conversion",
            source_aliases=("S1",),
        )


@pytest.mark.parametrize(("target_format", "answer"), [("decimal", "0.625"), ("percent", "62.5%")])
def test_fraction_proposal_normalization(target_format, answer):
    proposal = StandardFractionAnswerProposal(
        numerator=5,
        denominator=8,
        target_format=target_format,
        proposed_answer="99",
        target_concept="Fraction conversion",
        source_aliases=("S1",),
    )

    result = normalize_fraction_proposal(
        proposal,
        "numeric",
    )

    assert result.candidate.problem.value == "5/8"
    assert result.candidate.proposed_answer.value == answer
    assert MathVerificationEngine().verify_item(result.candidate).status == "validated"
    assert (
        classify_math_difficulty(
            result.candidate,
            "MATH-001",
        )
        == ItemDifficulty.STANDARD
    )


def test_fraction_multiple_choice_normalization():
    proposal = StandardFractionChoiceProposal(
        numerator=5,
        denominator=8,
        target_format="decimal",
        choices=("0.5", "0.625", "0.75", "0.8"),
        correct_choice_index=1,
        target_concept="Fraction conversion",
        source_aliases=("S1",),
    )

    result = normalize_fraction_proposal(
        proposal,
        "multiple_choice",
    )

    assert result.candidate.proposed_correct_choice_id == "B"

    assert MathVerificationEngine().verify_item(result.candidate).status == "validated"
