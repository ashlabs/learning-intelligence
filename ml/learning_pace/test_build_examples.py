import unittest

from build_examples import build_examples, outcome_label
from prepare_histories import replay_history
from test_prepare_histories import interaction


class LearningPaceLabelTests(unittest.TestCase):
    def test_attainment_within_horizon(self):
        self.assertEqual(outcome_label(3, 5, 5, 3), 1)

    def test_attainment_outside_horizon(self):
        self.assertEqual(outcome_label(3, 8, 8, 3), 0)
        self.assertEqual(outcome_label(3, 8, 8, 5), 1)

    def test_observed_negative(self):
        self.assertEqual(outcome_label(3, 6, None, 3), 0)

    def test_unknown_outcome(self):
        self.assertIsNone(outcome_label(3, 5, None, 3))

    def test_prediction_before_first_attainment_only(self):
        rows = list(
            replay_history(
                [
                    interaction(1, correct="0"),
                    interaction(2),
                    interaction(3),
                    interaction(4),
                    interaction(5, correct="0"),
                ]
            )
        )

        examples = list(build_examples(rows))

        self.assertEqual(len(examples), 1)
        self.assertEqual(examples[0]["label_3"], 1)
        self.assertEqual(examples[0]["label_5"], 1)
        self.assertAlmostEqual(examples[0]["eligible_accuracy"], 2 / 3)

    def test_assistance_interrupts_future_attainment(self):
        rows = list(
            replay_history(
                [
                    interaction(1, correct="0"),
                    interaction(2),
                    interaction(3),
                    interaction(4, first_action="1"),
                    interaction(5),
                ]
            )
        )

        examples = list(build_examples(rows))

        self.assertIsNone(examples[0]["label_3"])
        self.assertIsNone(examples[0]["label_5"])

    def test_unsupported_skill_excluded(self):
        rows = list(
            replay_history(
                [interaction(i, skill_id="34", correct="0") for i in range(1, 8)]
            )
        )

        self.assertEqual(list(build_examples(rows)), [])


if __name__ == "__main__":
    unittest.main()
