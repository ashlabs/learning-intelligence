"""Evaluate the frozen learning pace release candidate."""

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import pandas as pd
from diagnostics import diagnostic_tables
from models import predict_heads, train_heads
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

FROZEN_DATA_SHA256 = "25b5d348ff69c86e49b01b87cbf1f7fa8ecf18125a98e8c3bf5b5e73bcb8604d"


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def evaluate(source, output_dir):
    if sha256(source) != FROZEN_DATA_SHA256:
        raise ValueError("Frozen dataset checksum mismatch")

    data = pd.read_csv(source, dtype={"learner_id": str})

    if data.groupby("learner_id")["partition"].nunique().max() != 1:
        raise ValueError("Learner overlap between partitions")

    train = data[data["partition"] == "train"]
    test = data[data["partition"] == "test"]

    baseline_heads = train_heads(train, "skill_streak_rate")
    candidate_heads = train_heads(train, "gradient_boosting")

    predictions = {
        "baseline": predict_heads(*baseline_heads, test),
        "boosting": predict_heads(*candidate_heads, test),
    }

    results = []

    for candidate, (p3, p5) in predictions.items():
        if not ((p3 >= 0) & (p5 <= 1) & (p5 >= p3)).all():
            raise ValueError("Invalid horizon probabilities")

        for horizon, probabilities in ((3, p3), (5, p5)):
            label = test[f"label_{horizon}"]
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
    tables = diagnostic_tables(test, predictions)

    comparison = metrics.pivot(
        index="horizon",
        columns="candidate",
        values="brier",
    )

    calibration = tables["diagnostic_summary"]
    candidate_calibration = calibration[calibration["candidate"] == "boosting"]

    overall_pass = bool(
        (comparison["boosting"] < comparison["baseline"]).all()
        and (candidate_calibration["calibration_error"] <= 0.10).all()
    )

    skills = tables["skill_metrics"].copy()

    skills["brier_delta"] = skills["boosting_brier"] - skills["baseline_brier"]

    skills["passes_gate"] = (
        (skills["learners"] >= 20)
        & (skills["observed_rate"] > 0)
        & (skills["observed_rate"] < 1)
        & (skills["brier_delta"] <= 0.02)
    )

    supported_skills = sorted(
        skill
        for skill, group in skills.groupby("skill")
        if overall_pass and len(group) == 2 and group["passes_gate"].all()
    )

    output_dir.mkdir(parents=True, exist_ok=True)

    # Persist the exact candidate used for held-out evaluation.
    model_path = output_dir / "candidate_model.joblib"

    joblib.dump(
        {
            "head_a": candidate_heads[0],
            "head_b": candidate_heads[1],
        },
        model_path,
    )

    decision = {
        "candidate": "gradient_boosting",
        "dataset_sha256": FROZEN_DATA_SHA256,
        "model_sha256": sha256(model_path),
        "overall_gate_pass": overall_pass,
        "supported_skills": supported_skills,
        "unsupported_skills": sorted(
            {f"MATH-{i:03d}" for i in range(1, 9)} - set(supported_skills)
        ),
    }

    tables["skill_metrics"] = skills
    tables["overall_metrics"] = metrics

    for name, table in tables.items():
        table.to_csv(
            output_dir / f"test_{name}.csv",
            index=False,
        )

        if name != "calibration":
            print(f"\n{name.upper()}")
            print(table.round(4).to_string(index=False))

    decision_json = json.dumps(decision, indent=2)

    (output_dir / "test_release_gate.json").write_text(
        decision_json + "\n",
        encoding="utf-8",
    )

    print("\nRELEASE EVALUATION")
    print(decision_json)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    evaluate(args.source, args.output_dir)
