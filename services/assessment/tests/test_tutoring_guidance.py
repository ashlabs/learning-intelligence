"""Regression coverage for explicit, deterministic tutoring help."""

from fractions import Fraction
from types import SimpleNamespace
from unittest import TestCase

from app.services.conversational_tutoring import (
    Checkpoint,
    GuidanceDecision,
    TutorDecision,
    choose_guidance,
    evaluate_checkpoint,
)


class UnusedProvider:
    def generate(self, request):
        raise AssertionError("Explicit help should not require an LLM call")


class RecordingProvider:
    def __init__(self):
        self.calls = 0

    def generate(self, request):
        self.calls += 1
        return SimpleNamespace(output=TutorDecision(action="clarify"), model="test-model")


class TutoringGuidanceTests(TestCase):
    def setUp(self):
        self.checkpoint = Checkpoint(
            "What is the least common denominator?",
            Fraction(12),
            "Find a common multiple of both denominators.",
        )

    def test_explicit_help_gets_verified_checkpoint_hint_without_llm(self):
        for response in ("I'm stuck", "I’m stuck!", " I DON'T KNOW ", "hint", "I need a hint"):
            with self.subTest(response=response):
                evaluation = evaluate_checkpoint(self.checkpoint, response)
                self.assertEqual(evaluation, "unrecognized")
                self.assertEqual(
                    choose_guidance(UnusedProvider(), self.checkpoint, response, evaluation, 1, []),
                    GuidanceDecision("hint", "deterministic"),
                )

    def test_repeated_help_explains_intermediate_step(self):
        self.assertEqual(
            choose_guidance(UnusedProvider(), self.checkpoint, "I'm stuck", "unrecognized", 2, []),
            GuidanceDecision("explain_step", "deterministic"),
        )

    def test_ordinary_incorrect_answer_retains_bounded_llm_decision(self):
        provider = RecordingProvider()
        self.assertEqual(evaluate_checkpoint(self.checkpoint, "6"), "incorrect")
        self.assertEqual(
            choose_guidance(provider, self.checkpoint, "6", "incorrect", 1, []),
            GuidanceDecision("clarify", "model", "test-model"),
        )
        self.assertEqual(provider.calls, 1)

    def test_repeated_misses_remain_bounded(self):
        self.assertEqual(
            choose_guidance(UnusedProvider(), self.checkpoint, "6", "incorrect", 3, []),
            GuidanceDecision("explain_step", "deterministic"),
        )

    def test_checkpoint_grading_remains_deterministic(self):
        self.assertEqual(evaluate_checkpoint(self.checkpoint, "12"), "correct")
        self.assertEqual(evaluate_checkpoint(self.checkpoint, "8"), "incorrect")
        self.assertEqual(evaluate_checkpoint(self.checkpoint, "I am stuck"), "unrecognized")
