import unittest
from collections import Counter

from split_examples import assign_partitions


class PartitionTests(unittest.TestCase):
    def test_partition_sizes(self):
        assignments = assign_partitions(str(i) for i in range(20))

        self.assertEqual(
            Counter(assignments.values()),
            {"train": 14, "validation": 3, "test": 3},
        )

    def test_reproducibility(self):
        learners = [str(i) for i in range(20)]

        self.assertEqual(
            assign_partitions(learners),
            assign_partitions(reversed(learners)),
        )

    def test_duplicate_learner_identity(self):
        learners = [str(i) for i in range(20)]

        self.assertEqual(
            assign_partitions(learners),
            assign_partitions(learners * 3),
        )
