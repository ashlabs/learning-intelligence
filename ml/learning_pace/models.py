"""Learning pace predictive model components."""

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

SEED = 42

CATEGORICAL_FEATURES = [
    "skill_code",
    "current_streak",
]

NUMERIC_FEATURES = [
    "eligible_opportunities",
    "eligible_accuracy",
    "eligible_fraction",
]

FEATURES = CATEGORICAL_FEATURES + NUMERIC_FEATURES

CANDIDATES = [
    "global_rate",
    "skill_streak_rate",
    "logistic_regression",
    "gradient_boosting",
]


class SkillStreakBaseline:
    """Smoothed historical attainment rate by skill and streak."""

    def fit(self, X, y):
        self.global_rate = float(np.mean(y))
        self.prior_strength = 20

        groups = (
            X[["skill_code", "current_streak"]]
            .assign(target=np.asarray(y))
            .groupby(["skill_code", "current_streak"])["target"]
            .agg(["sum", "count"])
        )

        self.rates = (
            (groups["sum"] + self.prior_strength * self.global_rate)
            / (groups["count"] + self.prior_strength)
        ).to_dict()

        return self

    def predict_proba(self, X):
        keys = X[["skill_code", "current_streak"]].itertuples(index=False, name=None)

        probabilities = np.array(
            [self.rates.get(key, self.global_rate) for key in keys]
        )

        return np.column_stack([1 - probabilities, probabilities])


def make_model(candidate):
    if candidate == "global_rate":
        return DummyClassifier(strategy="prior")

    if candidate == "skill_streak_rate":
        return SkillStreakBaseline()

    preprocessing = ColumnTransformer(
        [
            (
                "categorical",
                OneHotEncoder(
                    handle_unknown="error",
                    sparse_output=False,
                ),
                CATEGORICAL_FEATURES,
            ),
            (
                "numeric",
                StandardScaler(),
                NUMERIC_FEATURES,
            ),
        ]
    )

    if candidate == "logistic_regression":
        estimator = LogisticRegression(
            max_iter=1000,
            random_state=SEED,
        )
    elif candidate == "gradient_boosting":
        estimator = GradientBoostingClassifier(
            n_estimators=100,
            learning_rate=0.05,
            max_depth=2,
            min_samples_leaf=25,
            random_state=SEED,
        )
    else:
        raise ValueError(f"Unknown model: {candidate}")

    return Pipeline(
        [
            ("preprocessing", preprocessing),
            ("estimator", estimator),
        ]
    )


def training_cohorts(data):
    if not data["partition"].eq("train").all():
        raise ValueError("Only training data can be used to fit models")

    cohort_a = data[data["label_3"].notna()]

    cohort_b = data[data["label_3"].eq(0) & data["label_5"].notna()]

    return cohort_a, cohort_b


def train_heads(data, candidate):
    cohort_a, cohort_b = training_cohorts(data)

    head_a = make_model(candidate).fit(
        cohort_a[FEATURES],
        cohort_a["label_3"].astype(int),
    )

    head_b = make_model(candidate).fit(
        cohort_b[FEATURES],
        cohort_b["label_5"].astype(int),
    )

    return head_a, head_b


def combine_probabilities(p3, conditional_p45):
    return p3 + (1 - p3) * conditional_p45


def predict_heads(head_a, head_b, data):
    features = data[FEATURES]

    p3 = head_a.predict_proba(features)[:, 1]
    conditional_p45 = head_b.predict_proba(features)[:, 1]

    p5 = combine_probabilities(p3, conditional_p45)

    return p3, p5
