import unittest

import numpy as np
import pandas as pd
from models import combine_probabilities, training_cohorts


class LearningPaceModelTests(unittest.TestCase):
    def test_probability_composition(self):
        p3 = np.array([0.0, 0.6, 1.0])
        conditional = np.array([0.5, 0.5, 0.5])

        p5 = combine_probabilities(p3, conditional)

        np.testing.assert_allclose(p5, [0.5, 0.8, 1.0])
        self.assertTrue((p5 >= p3).all())

    def test_training_cohorts(self):
        data = pd.DataFrame(
            {
                "partition": ["train"] * 5,
                "label_3": [1, 0, 0, 0, None],
                "label_5": [1, 1, 0, None, None],
            }
        )

        cohort_a, cohort_b = training_cohorts(data)

        self.assertEqual(list(cohort_a.index), [0, 1, 2, 3])
        self.assertEqual(list(cohort_b.index), [1, 2])

    def test_reject_non_training_data(self):
        data = pd.DataFrame({"partition": ["validation"]})

        with self.assertRaises(ValueError):
            training_cohorts(data)
