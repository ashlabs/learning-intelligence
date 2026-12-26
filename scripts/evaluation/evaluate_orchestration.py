"""Evaluate the deployed orchestration policy and its real LLM on fixed synthetic states.

Run inside learning-orchestration. No databases or learner records are changed.
Predictions are scenario inputs, not new predictive model evaluations.
"""

from collections import Counter
from datetime import UTC, datetime
import json
import os
import sys
from time import perf_counter
from uuid import UUID

from app.core.config import OrchestrationSettings
from app.llm.ollama import OllamaProvider
from app.llm.provider import LLMProviderError
from app.schemas.decision import (
    LearningObservation, LearningPace, LearningTarget, PaceProbabilities,
    PresentationOutcome, SkillState,
)
from app.services.decision_engine import choose_learning_action

TARGET = LearningTarget(
    objective_id=UUID(int=1), skill_id=UUID(int=2), skill_code="MATH-007",
    title="Evaluate expressions using order of operations", alignment="direct",
)
PREREQUISITE = LearningTarget(
    objective_id=UUID(int=3), skill_id=UUID(int=4), skill_code="MATH-003",
    title="Add and subtract integers", alignment="direct",
)
# The prerequisite is a deliberately synthetic approved relationship for policy
# testing; this does not assert that it is the actual published relationship.
F, S, A = "foundational", "standard", "advanced"


def progress(revision=4, streak=2, attained=False, assisted=False):
    return SkillState(
        revision=revision, total_evidence_count=4 + int(assisted or attained),
        independent_evidence_count=4 + int(attained),
        independent_correct_count=3 + int(attained),
        current_correct_streak=streak,
        criterion_attained_at="2026-12-24T00:00:00Z" if attained else None,
    )


def pace(within_3=None, within_5=None, revision=4, reason="insufficient_eligible_opportunities"):
    if within_3 is None:
        return LearningPace(status="not_applicable", reason=reason)
    return LearningPace(
        status="available", state_revision=revision,
        model_version="learning-pace-1.0.0",
        probabilities=PaceProbabilities(within_3=within_3, within_5=within_5),
    )


def outcome(status="completed", correct=True, assistance="independent", **kwargs):
    return PresentationOutcome(
        presentation_id=UUID(int=5), status=status, difficulty=S,
        last_grading_status=kwargs.pop("last_grading_status", "verified"),
        last_is_correct=correct, last_assistance_status=assistance, **kwargs,
    )


def observation(**kwargs):
    return LearningObservation(
        curriculum_id=UUID(int=6), target=TARGET,
        pace=kwargs.pop("pace", pace()), **kwargs,
    )


def action(name, difficulty=None, target=TARGET):
    return (name, difficulty, target.skill_code)


def scenario(name, observed, allowed, use_prediction=False, deterministic=False,
             prefer=None, injected_outage=False):
    return {
        "name": name, "observation": observed, "allowed": set(allowed),
        "prediction_expected": use_prediction, "deterministic_expected": deterministic,
        "preferred_action": prefer, "injected_outage": injected_outage,
    }


def scenarios():
    incorrect = [
        action("tutoring"), action("practice", F), action("practice", S),
        action("continue_question"),
    ]
    return [
        scenario("cold_start", observation(), [
            action("practice", F), action("practice", S),
        ]),
        scenario("incorrect_standard_answer", observation(
            state=progress(streak=0),
            outcome=outcome(status="active", correct=False, incorrect_count=1),
        ), incorrect, prefer="tutoring"),
        scenario("repeated_incorrect_answers", observation(
            state=progress(streak=0),
            outcome=outcome(status="active", correct=False, incorrect_count=2),
            prerequisite=PREREQUISITE,
        ), incorrect + [
            action("prerequisite_practice", F, PREREQUISITE),
            action("study_resources"),
        ]),
        scenario("independent_success_high_pace", observation(
            state=progress(), pace=pace(.80, .90), outcome=outcome(),
            prerequisite=PREREQUISITE,
        ), [action("practice", A), action("practice", S)], use_prediction=True),
        scenario("independent_success_low_pace", observation(
            state=progress(), pace=pace(.20, .40), outcome=outcome(),
            prerequisite=PREREQUISITE,
        ), [
            action("practice", S), action("practice", F),
            action("prerequisite_practice", F, PREREQUISITE),
            action("study_resources"),
        ], use_prediction=True),
        scenario("assisted_success", observation(
            state=progress(revision=5, streak=0, assisted=True),
            pace=pace(reason="latest_evidence_ineligible"),
            outcome=outcome(assistance="assisted"),
        ), [action("reassessment", S), action("practice", S), action("practice", F)],
            prefer="reassessment"),
        scenario("invalid_answer_format", observation(
            outcome=outcome(status="active", correct=None, last_grading_status="invalid"),
        ), [action("continue_question")], deterministic=True),
        scenario("unsynchronized_evidence", observation(
            outcome=outcome(pending_evidence_count=1),
        ), [action("synchronize_evidence")], deterministic=True),
        scenario("stale_high_prediction", observation(
            state=progress(revision=5, streak=1),
            pace=pace(.85, .95, revision=4), outcome=outcome(),
        ), [action("practice", S)], deterministic=True),
        scenario("criterion_attained", observation(
            state=progress(revision=5, streak=3, attained=True),
            pace=pace(reason="criterion_already_attained"),
            outcome=outcome(), topic_targets=[TARGET],
        ), [
            action("reassessment", A), action("topic_reassessment", S),
            action("practice", A), action("practice", S),
        ]),
        scenario("injected_model_outage", observation(), [
            action("practice", F), action("practice", S),
        ], deterministic=True, injected_outage=True),
    ]


class InjectedOutage:
    """Explicit fault injection, not a claim that the real provider was down."""
    def generate(self, request):
        raise LLMProviderError("Evaluation: simulated provider outage")


def key(candidate):
    return (candidate.action, candidate.difficulty, candidate.target.skill_code)


def evaluate(settings, provider):
    results = []
    for case in scenarios():
        started = perf_counter()
        result = choose_learning_action(
            case["observation"],
            InjectedOutage() if case["injected_outage"] else provider,
        )
        elapsed = perf_counter() - started
        actual = {key(candidate) for candidate in result.candidates}
        expected = case["allowed"]
        selected = result.selected
        checks = {
            "candidate_set_matches_predeclared_policy": actual == expected,
            "selected_action_is_permitted": key(selected) in expected
            and selected in result.candidates,
            "prediction_usage_matches_expectation": result.prediction_used
            == case["prediction_expected"],
            "required_deterministic_decision": (
                not case["deterministic_expected"]
                or result.decision_source == "deterministic"
            ),
            "topic_plan_contains_only_direct_targets": (
                all(target.alignment == "direct" for target in selected.assessment_plan)
                and (selected.action != "topic_reassessment" or bool(selected.assessment_plan))
            ),
        }
        preferred = case["preferred_action"]
        results.append({
            "scenario": case["name"],
            "observation": case["observation"].model_dump(mode="json"),
            "expected_candidates": sorted(expected, key=str),
            "expected_prediction_used": case["prediction_expected"],
            "injected_model_outage": case["injected_outage"],
            "decision": result.model_dump(mode="json"),
            "checks": checks,
            "passed": all(checks.values()),
            "preferred_action": preferred,
            "preferred_action_selected": selected.action == preferred if preferred else None,
            "elapsed_seconds": round(elapsed, 3),
        })
        print(
            f"{case['name']}: {'PASS' if all(checks.values()) else 'FAIL'} | "
            f"{selected.action}/{selected.difficulty} | {result.decision_source} | "
            f"prediction_used={result.prediction_used}",
            file=sys.stderr, flush=True,
        )
    invoked = [
        row for row in results
        if len(row["expected_candidates"]) > 1 and not row["injected_model_outage"]
    ]
    summary = {
        "scenarios": len(results),
        "policy_checks_passed": sum(row["passed"] for row in results),
        "decision_sources": dict(Counter(row["decision"]["decision_source"] for row in results)),
        "real_model_selection_opportunities": len(invoked),
        "real_model_selections": sum(row["decision"]["decision_source"] == "model" for row in invoked),
        "real_model_fallbacks": sum(row["decision"]["decision_source"] != "model" for row in invoked),
        "prediction_used": sum(row["decision"]["prediction_used"] for row in results),
        "preference_checks": {
            row["scenario"]: row["preferred_action_selected"] for row in results
            if row["preferred_action"] is not None
        },
    }
    return {
        "evaluation": "bounded-orchestration-v1",
        "implementation_commit": os.getenv("EVALUATION_COMMIT", "not_recorded"),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "configured_model": settings.model,
        "method": "Fixed synthetic observations, production decision engine and real Ollama "
                  "provider, one decision per scenario; one explicitly injected model outage. "
                  "No database writes, no learner outcomes or empirical learning effects measured.",
        "summary": summary,
        "cases": results,
    }


if __name__ == "__main__":
    settings = OrchestrationSettings()
    provider = OllamaProvider(
        base_url=settings.ollama_url, model=settings.model,
        timeout_seconds=settings.model_timeout,
    )
    report = evaluate(settings, provider)
    json.dump(report, sys.stdout, indent=2)
    print()
    sys.exit(0 if report["summary"]["policy_checks_passed"] == report["summary"]["scenarios"] else 1)
