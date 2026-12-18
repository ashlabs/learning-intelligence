"""Train candidate models and evaluate on validation data only."""

import argparse
from pathlib import Path

import pandas as pd
from models import (
    CANDIDATES,
    predict_heads,
    train_heads,
    training_cohorts,
)
from sklearn.metrics import (
    brier_score_loss,
    log_loss,
    roc_auc_score,
)


def run_experiment(source, output):
    data = pd.read_csv(source, dtype={"learner_id": str})

    if data.groupby("learner_id")["partition"].nunique().max() != 1:
        raise ValueError("Learner overlap between partitions")

    train = data[data["partition"] == "train"]
    validation = data[data["partition"] == "validation"]

    cohort_a, cohort_b = training_cohorts(train)

    print(f"Head A training examples: {len(cohort_a)}")
    print(f"Head B training examples: {len(cohort_b)}")

    results = []

    for candidate in CANDIDATES:
        print(f"\nTraining: {candidate}")

        head_a, head_b = train_heads(train, candidate)
        p3, p5 = predict_heads(head_a, head_b, validation)

        if not (p5 >= p3).all():
            raise ValueError("Inconsistent horizon probabilities")

        for horizon, probabilities in ((3, p3), (5, p5)):
            label = validation[f"label_{horizon}"]
            known = label.notna().to_numpy()

            y_true = label[known].astype(int)
            y_prob = probabilities[known]

            results.append(
                {
                    "candidate": candidate,
                    "horizon": horizon,
                    "examples": len(y_true),
                    "brier": brier_score_loss(y_true, y_prob),
                    "roc_auc": roc_auc_score(y_true, y_prob),
                    "log_loss": log_loss(y_true, y_prob),
                    "mean_prediction": y_prob.mean(),
                    "observed_rate": y_true.mean(),
                }
            )

    metrics = pd.DataFrame(results)

    print("\nVALIDATION METRICS")
    print(metrics.round(4).to_string(index=False))

    print("\nCANDIDATE RANKING — MEAN BRIER SCORE")
    print(
        metrics.groupby("candidate")["brier"].mean().sort_values().round(4).to_string()
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(output, index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    run_experiment(args.source, args.output)
