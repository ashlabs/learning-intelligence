import unittest

from prepare_histories import complete_history, replay_history


def interaction(order, **overrides):
    row = {
        "user_id": "learner-1",
        "skill_id": "47",
        "order_id": str(order),
        "problem_id": str(order),
        "opportunity_original": str(order),
        "correct": "1",
        "first_action": "0",
        "attempt_count": "1",
        "hint_count": "0",
    }
    row.update(overrides)
    return row


class HistoryPreparationTests(unittest.TestCase):
    def test_complete_history(self):
        self.assertTrue(complete_history([interaction(1), interaction(2)]))

    def test_incomplete_history(self):
        self.assertFalse(complete_history([interaction(1), interaction(3)]))

    def test_combined_source_skill_history(self):
        rows = [
            interaction(1, skill_id="61", opportunity_original="1"),
            interaction(2, skill_id="67", opportunity_original="1"),
            interaction(3, skill_id="61", opportunity_original="2"),
            interaction(4, skill_id="67", opportunity_original="2"),
        ]

        self.assertTrue(complete_history(rows))

        records = list(replay_history(rows))

        self.assertEqual(records[-1]["skill_code"], "MATH-006")
        self.assertEqual(records[-1]["first_criterion_opportunity"], 3)

    def test_assisted_and_repeated_items(self):
        rows = [
            interaction(1, first_action="1"),
            interaction(2, problem_id="1"),
            interaction(3),
            interaction(4),
            interaction(5),
            interaction(6, problem_id="3"),
        ]

        records = list(replay_history(rows))

        self.assertEqual(
            [r["eligible"] for r in records],
            [0, 0, 1, 1, 1, 0],
        )
        self.assertEqual(
            [r["current_streak"] for r in records],
            [0, 0, 1, 2, 3, 0],
        )
        self.assertEqual(records[-1]["eligible_opportunities"], 3)
        self.assertEqual(records[-1]["first_criterion_opportunity"], 3)

    def test_incorrect_first_response_with_subsequent_hints(self):
        rows = [
            interaction(1),
            interaction(2),
            interaction(3, correct="0", hint_count="3"),
        ]

        records = list(replay_history(rows))

        self.assertEqual(records[-1]["eligible"], 1)
        self.assertEqual(records[-1]["correct"], "0")
        self.assertEqual(records[-1]["current_streak"], 0)
        self.assertIsNone(records[-1]["first_criterion_opportunity"])

    def test_invalid_response_resets_streak(self):
        rows = [
            interaction(1),
            interaction(2),
            interaction(3, attempt_count="0"),
        ]

        records = list(replay_history(rows))

        self.assertEqual(records[-1]["eligible"], 0)
        self.assertEqual(records[-1]["eligible_opportunities"], 2)
        self.assertEqual(records[-1]["current_streak"], 0)


if __name__ == "__main__":
    unittest.main()
