import json
from dataclasses import replace
from hashlib import sha256
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import AssessmentGenerationSettings
from app.integrations.curriculum_grounding import GroundingExcerpt
from app.llm.provider import GenerationResult, LLMOutputError, LLMProviderError
from app.models.assessment_item import ItemDifficulty, ItemQuestionType
from app.schemas.assessment_item import SourceSegmentReference
from app.schemas.question_generation import (
    AssessmentGenerationRequest,
    NumericArithmeticProposal,
    NumericRepresentationProposal,
    QuestionGenerationSnapshot,
    RepresentationQuestionProposal,
    StandardFractionAnswerProposal,
    StandardFractionChoiceProposal,
    StandardNumericParameters,
)
from app.services.math_difficulty import classify_math_difficulty
from app.services.math_question import math_problem_signature
from app.services.math_verification import MathVerificationEngine
from app.services.question_generation import (
    QuestionGenerator,
    StandardProblemExhaustedError,
    VerifiedStandardTemplate,
    STANDARD_NUMERIC_VARIANTS,
    excluded_problem_signatures,
    normalize_fraction_proposal,
    normalize_standard_numeric_parameters,
    select_unused_standard_problem,
)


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


@pytest.mark.parametrize(
    ("skill_code", "a", "b", "variant", "problem_field", "problem_value", "answer"),
    [
        ("MATH-001", 3, 7, 1, "value", "5/8", "0.625"),
        ("MATH-001", 3, 7, 2, "value", "5/8", "62.5%"),
        ("MATH-003", 18, 7, 3, "expression", "18-(-7)", "25"),
    ],
)
def test_catalogue_generation_for_previously_specialized_skills(
    snapshot, skill_code, a, b, variant, problem_field, problem_value, answer
):
    snapshot = snapshot.model_copy(
        update={
            "skill_code": skill_code,
            "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
        }
    )
    service, provider = generator()
    provider.generate.return_value = replace(
        provider.generate.return_value,
        output=StandardNumericParameters(magnitude_a=a, magnitude_b=b, variant=variant),
    )

    result = service.propose(snapshot, attempt=1)

    assert provider.generate.call_args.args[0].response_schema is StandardNumericParameters
    assert getattr(result.draft.candidate.problem, problem_field) == problem_value
    assert result.draft.candidate.proposed_answer.value == answer
    assert result.draft.source_references == (snapshot.excerpts[0].reference,)
    assert result.metadata["model_answer_evaluation"] == "not_provided"
    assert result.metadata["source_selection_method"] == "approved_objective_context"


def test_standard_fraction_multiple_choice_still_requires_valid_source_aliases(snapshot):
    snapshot = snapshot.model_copy(
        update={
            "skill_code": "MATH-001",
            "request": snapshot.request.model_copy(
                update={
                    "difficulty": ItemDifficulty.STANDARD,
                    "question_type": ItemQuestionType.MULTIPLE_CHOICE,
                }
            ),
        }
    )
    service, provider = generator()
    provider.generate.return_value = replace(
        provider.generate.return_value,
        output=StandardFractionChoiceProposal(
            numerator=5,
            denominator=8,
            target_format="decimal",
            choices=("0.5", "0.625", "0.75", "0.8"),
            correct_choice_index=1,
            target_concept="Fraction conversion",
            source_aliases=("S99",),
        ),
    )
    with pytest.raises(LLMOutputError, match="Invalid source references"):
        service.propose(snapshot, attempt=1)
    assert provider.generate.call_args.args[0].response_schema is StandardFractionChoiceProposal


@pytest.mark.parametrize("skill_code", sorted(STANDARD_NUMERIC_VARIANTS))
@pytest.mark.parametrize("variant", range(1, 5))
@pytest.mark.parametrize(("a", "b"), [(1, 1), (7, 13), (20, 20)])
def test_catalogue_standard_parameters_are_verified(skill_code, variant, a, b):
    proposal = StandardNumericParameters(
        magnitude_a=a,
        magnitude_b=b,
        variant=variant,
    )
    candidate = normalize_standard_numeric_parameters(
        proposal, skill_code, "Approved skill", ()
    ).candidate

    assert candidate.question_type == "numeric"
    assert classify_math_difficulty(candidate, skill_code) == ItemDifficulty.STANDARD
    assert MathVerificationEngine().verify_item(candidate).status == "validated"


@pytest.mark.parametrize("skill_code", sorted(STANDARD_NUMERIC_VARIANTS))
@pytest.mark.parametrize("grounded", [True, False])
def test_catalogue_standard_generation_uses_approved_context(snapshot, skill_code, grounded):
    snapshot = snapshot.model_copy(
        update={
            "skill_code": skill_code,
            "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
            "excerpts": snapshot.excerpts if grounded else (),
        }
    )
    service, provider = generator()
    provider.generate.return_value = replace(
        provider.generate.return_value,
        output=StandardNumericParameters(magnitude_a=8, magnitude_b=3, variant=3),
    )

    result = service.propose(snapshot, attempt=1)
    request = provider.generate.call_args.args[0]
    assert request.response_schema is StandardNumericParameters
    assert len(json.loads(request.user_prompt)["standard_variants"]) == 4
    assert result.draft.source_references == tuple(excerpt.reference for excerpt in snapshot.excerpts)
    assert result.metadata["prompt_version"] == "assessment-question-v10-standard-catalogue"
    assert result.metadata["source_selection_method"] == "approved_objective_context"
    assert result.metadata["generation_strategy"] == "constrained_standard_numeric"
    assert result.metadata["novelty_adjusted"] is False
    assert result.metadata["model_parameters"] == result.metadata["selected_parameters"]
    assert result.metadata["answer_key_source"] == "deterministic_solver"
    assert result.metadata["grounding_mode"] == ("source_excerpts" if grounded else "published_objective")
    assert classify_math_difficulty(result.draft.candidate, skill_code) == ItemDifficulty.STANDARD
    assert MathVerificationEngine().verify_item(result.draft.candidate).status == "validated"


@pytest.mark.parametrize(
    "override",
    [
        {"magnitude_a": 0},
        {"magnitude_b": 21},
        {"magnitude_a": 1.5},
        {"variant": 5},
        {"source_aliases": ["S99"]},
        {"problem": {"problem_type": "arithmetic", "expression": "1+2"}},
    ],
)
def test_catalogue_parameter_contract_rejects_invalid_fields(override):
    with pytest.raises(ValidationError):
        StandardNumericParameters.model_validate(
            {"magnitude_a": 7, "magnitude_b": 9, "variant": 3, **override}
        )

@pytest.mark.parametrize("skill_code", sorted(STANDARD_NUMERIC_VARIANTS))
def test_catalogue_avoids_existing_signatures_without_another_model_call(snapshot, skill_code):
    snapshot = snapshot.model_copy(
        update={
            "skill_code": skill_code,
            "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
        }
    )
    parameters = StandardNumericParameters(magnitude_a=8, magnitude_b=3, variant=3)
    duplicate = normalize_standard_numeric_parameters(
        parameters, skill_code, "Existing problem", ()
    ).candidate.problem
    signature = math_problem_signature(duplicate)

    service, provider = generator()
    provider.generate.return_value = replace(provider.generate.return_value, output=parameters)
    result = service.propose(
        snapshot,
        attempt=1,
        seed=42,
        existing_problem_signatures=frozenset({signature}),
    )

    provider.generate.assert_called_once()
    assert signature not in provider.generate.call_args.args[0].user_prompt
    assert math_problem_signature(result.draft.candidate.problem) != signature
    assert result.metadata["novelty_adjusted"] is True
    assert result.metadata["model_parameters"] == parameters.model_dump(mode="json")
    assert result.metadata["selected_parameters"]["variant"] == parameters.variant
    assert result.metadata["excluded_signature_count"] == 1
    assert classify_math_difficulty(result.draft.candidate, skill_code) == ItemDifficulty.STANDARD
    assert MathVerificationEngine().verify_item(result.draft.candidate).status == "validated"


def test_catalogue_recognizes_reordered_duplicate_and_invalid_rejected_problem(snapshot):
    snapshot = snapshot.model_copy(
        update={
            "skill_code": "MATH-004",
            "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
        }
    )
    parameters = StandardNumericParameters(magnitude_a=8, magnitude_b=3, variant=3)
    duplicate = normalize_standard_numeric_parameters(
        parameters, "MATH-004", "Fraction addition", ()
    ).candidate.problem
    signature = math_problem_signature(duplicate)
    avoid_problems = (
        {"problem_type": "arithmetic", "expression": "(3/7)+(2/4)"},
        {"problem_type": "arithmetic", "expression": "1/0"},
    )
    assert excluded_problem_signatures(avoid_problems, frozenset()) == frozenset({signature})

    service, provider = generator()
    provider.generate.return_value = replace(provider.generate.return_value, output=parameters)
    result = service.propose(snapshot, attempt=1, seed=42, avoid_problems=avoid_problems)
    repeat = service.propose(snapshot, attempt=1, seed=42, avoid_problems=avoid_problems)

    assert math_problem_signature(result.draft.candidate.problem) != signature
    assert result.draft.candidate.problem == repeat.draft.candidate.problem
    assert result.metadata["novelty_adjusted"] is True
    assert result.metadata["excluded_signature_count"] == 1


def _all_signatures(skill_code, variants):
    return frozenset(
        math_problem_signature(
            normalize_standard_numeric_parameters(
                StandardNumericParameters(magnitude_a=a, magnitude_b=b, variant=variant),
                skill_code, "Existing problem", (),
            ).candidate.problem
        )
        for variant in variants
        for a in range(1, 21)
        for b in range(1, 21)
    )


def test_exhausted_variant_uses_compatible_variant():
    parameters = StandardNumericParameters(magnitude_a=1, magnitude_b=1, variant=1)
    excluded = _all_signatures("MATH-004", (1,))
    selected, result = select_unused_standard_problem(
        parameters, "MATH-004", (), excluded, seed=42
    )
    assert selected.variant in (2, 3, 4)
    assert math_problem_signature(result.candidate.problem) not in excluded
    assert classify_math_difficulty(result.candidate, "MATH-004") == ItemDifficulty.STANDARD


def test_exhausted_conversion_form_does_not_switch_to_unrequested_format():
    parameters = StandardNumericParameters(magnitude_a=1, magnitude_b=1, variant=1)
    excluded = _all_signatures("MATH-001", (1, 3))
    with pytest.raises(StandardProblemExhaustedError, match="No unused standard problem"):
        select_unused_standard_problem(parameters, "MATH-001", (), excluded, seed=42)


@pytest.mark.parametrize("skill_code", sorted(STANDARD_NUMERIC_VARIANTS))
@pytest.mark.parametrize("failure, reason", [
    (LLMProviderError, "provider_unavailable"),
    (LLMOutputError, "invalid_model_output"),
])
def test_verified_standard_template_recovers_with_fresh_verified_question(
    snapshot, skill_code, failure, reason,
):
    snapshot = snapshot.model_copy(update={
        "skill_code": skill_code,
        "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
    })
    prior = VerifiedStandardTemplate(uuid4(), 2)
    service, provider = generator()
    provider.generate.side_effect = failure("Test generation failure")
    parameters = StandardNumericParameters(magnitude_a=7, magnitude_b=9, variant=2)
    existing = normalize_standard_numeric_parameters(
        parameters, skill_code, "Previous", (),
    ).candidate.problem
    exclusions = frozenset({math_problem_signature(existing)})

    result = service.propose(
        snapshot, attempt=1, seed=42, verified_templates=(prior,),
        existing_problem_signatures=exclusions,
    )

    provider.generate.assert_called_once()
    assert result.metadata["provider"] == "deterministic_template"
    assert result.metadata["model"] is None
    assert result.metadata["fallback_reason"] == reason
    assert result.metadata["fallback_reference_item_id"] == str(prior.item_id)
    assert result.metadata["generation_strategy"] == "verified_standard_template_fallback"
    assert result.metadata["selected_parameters"]["variant"] == prior.variant
    assert math_problem_signature(result.draft.candidate.problem) not in exclusions
    assert result.draft.source_references == tuple(excerpt.reference for excerpt in snapshot.excerpts)
    assert classify_math_difficulty(result.draft.candidate, skill_code) == ItemDifficulty.STANDARD
    assert MathVerificationEngine().verify_item(result.draft.candidate).status == "validated"


def test_no_verified_template_fails_closed(snapshot):
    snapshot = snapshot.model_copy(update={
        "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
    })
    service, provider = generator()
    provider.generate.side_effect = LLMProviderError("Offline")
    with pytest.raises(LLMProviderError, match="Offline"):
        service.propose(snapshot, attempt=1)


def test_verified_standard_template_cannot_change_requested_difficulty(snapshot):
    service, provider = generator()
    provider.generate.side_effect = LLMProviderError("Offline")
    with pytest.raises(LLMProviderError, match="Offline"):
        service.propose(snapshot, attempt=1, verified_templates=(VerifiedStandardTemplate(uuid4(), 1),))


def test_exhausted_verified_form_does_not_switch_to_unverified_forms(snapshot):
    snapshot = snapshot.model_copy(update={
        "skill_code": "MATH-001",
        "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
    })
    service, provider = generator()
    provider.generate.side_effect = LLMOutputError("Invalid")
    excluded = _all_signatures("MATH-001", (1,))
    with pytest.raises(StandardProblemExhaustedError, match="previously verified standard forms"):
        service.propose(
            snapshot, attempt=1, seed=42,
            verified_templates=(VerifiedStandardTemplate(uuid4(), 1),),
            existing_problem_signatures=excluded,
        )


def test_exhausted_fallback_during_provider_outage_is_fatal(snapshot):
    snapshot = snapshot.model_copy(update={
        "skill_code": "MATH-001",
        "request": snapshot.request.model_copy(update={"difficulty": ItemDifficulty.STANDARD}),
    })
    service, provider = generator()
    provider.generate.side_effect = LLMProviderError("Offline")
    excluded = _all_signatures("MATH-001", (1,))
    with pytest.raises(LLMProviderError, match="Provider unavailable and no unused"):
        service.propose(
            snapshot, attempt=1, seed=42,
            verified_templates=(VerifiedStandardTemplate(uuid4(), 1),),
            existing_problem_signatures=excluded,
        )
