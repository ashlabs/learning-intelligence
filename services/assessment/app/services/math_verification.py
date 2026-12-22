"""Independent item admission and mathematical grading."""

from fractions import Fraction

from app.schemas.math_item import (
    ChoiceSelection,
    MathItemCandidate,
    MathItemResponse,
)
from app.schemas.math_response import MathResponse
from app.services.math_response_verifier import (
    grade_response,
    parse_response_value,
)
from app.services.verification import (
    GradeResult,
    ItemVerificationResult,
    VerificationEngine,
)


class MathVerificationEngine(VerificationEngine[MathItemCandidate, MathItemResponse]):
    def verify_item(
        self,
        candidate: MathItemCandidate,
    ) -> ItemVerificationResult:
        if candidate.question_type == "multiple_choice":
            return self._verify_choices(candidate)

        answer = candidate.proposed_answer

        if answer is None:
            return ItemVerificationResult("rejected", "missing_answer")

        result = grade_response(
            candidate.problem,
            answer,
            candidate.rules,
        )

        if result.status != "verified" or result.is_correct is not True:
            return ItemVerificationResult("rejected", "invalid_proposed_answer")

        return ItemVerificationResult("validated", "answer_verified")

    def _verify_choices(
        self,
        candidate: MathItemCandidate,
    ) -> ItemVerificationResult:
        correct_ids: list[str] = []
        seen_values: set[Fraction] = set()

        for choice in candidate.choices:
            result = grade_response(
                candidate.problem,
                choice.response,
                candidate.rules,
            )

            if result.status != "verified" or result.reason not in {
                "correct",
                "incorrect_value",
            }:
                return ItemVerificationResult("rejected", "invalid_choice")

            value, _ = parse_response_value(
                choice.response.value,
                candidate.rules.allow_expression,
            )

            if value in seen_values:
                return ItemVerificationResult("rejected", "equivalent_choices")

            seen_values.add(value)

            if result.is_correct:
                correct_ids.append(choice.choice_id)

        if len(correct_ids) != 1:
            return ItemVerificationResult("rejected", "expected_one_correct_choice")

        if correct_ids[0] != candidate.proposed_correct_choice_id:
            return ItemVerificationResult("rejected", "incorrect_answer_key")

        return ItemVerificationResult("validated", "choices_verified")

    def grade(
        self,
        candidate: MathItemCandidate,
        response: MathItemResponse,
    ) -> GradeResult:
        if self.verify_item(candidate).status != "validated":
            return GradeResult("unverifiable", None, "item_not_validated")

        if candidate.question_type == "multiple_choice":
            if not isinstance(response, ChoiceSelection):
                return GradeResult("invalid", None, "invalid_response_type")

            for choice in candidate.choices:
                if choice.choice_id == response.choice_id:
                    return grade_response(
                        candidate.problem,
                        choice.response,
                        candidate.rules,
                    )

            return GradeResult("invalid", None, "unknown_choice")

        if not isinstance(response, MathResponse):
            return GradeResult("invalid", None, "invalid_response_type")

        return grade_response(
            candidate.problem,
            response,
            candidate.rules,
        )
