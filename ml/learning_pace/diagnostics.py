"""Evaluate skill-level performance and probability calibration."""

import argparse
from pathlib import Path

import pandas as pd
from models import predict_heads, train_heads

CANDIDATES = {
    "baseline": "skill_streak_rate",
    "logistic": "logistic_regression",
    "boosting": "gradient_boosting",
}

BINS = [0, 0.2, 0.4, 0.6, 0.8, 1.0]


def diagnostic_tables(data, predictions):
    skill_results = []
    calibration_results = []
    summary_results = []

    for index, horizon in enumerate((3, 5)):
        label = data[f"label_{horizon}"]
        known = label.notna().to_numpy()

        frame = data.loc[known, ["learner_id", "skill_code"]].copy()

        frame["actual"] = label[known].astype(int)

        for candidate, probabilities in predictions.items():
            frame[candidate] = probabilities[index][known]

        for skill, group in frame.groupby("skill_code"):
            result = {
                "skill": skill,
                "horizon": horizon,
                "examples": len(group),
                "learners": group["learner_id"].nunique(),
                "observed_rate": group["actual"].mean(),
            }

            for candidate in predictions:
                result[f"{candidate}_brier"] = (
                    (group[candidate] - group["actual"]) ** 2
                ).mean()

            skill_results.append(result)

        for candidate in predictions:
            bins = pd.cut(
                frame[candidate],
                bins=BINS,
                include_lowest=True,
            )

            calibration_error = 0.0

            for interval, group in frame.groupby(bins, observed=True):
                predicted = group[candidate].mean()
                observed = group["actual"].mean()

                calibration_error += len(group) * abs(predicted - observed)

                calibration_results.append(
                    {
                        "candidate": candidate,
                        "horizon": horizon,
                        "bin": str(interval),
                        "examples": len(group),
                        "predicted": predicted,
                        "observed": observed,
                    }
                )

            squared_error = (frame[candidate] - frame["actual"]) ** 2

            summary_results.append(
                {
                    "candidate": candidate,
                    "horizon": horizon,
                    "learner_macro_brier": squared_error.groupby(frame["learner_id"])
                    .mean()
                    .mean(),
                    "calibration_error": calibration_error / len(frame),
                }
            )

    return {
        "skill_metrics": pd.DataFrame(skill_results),
        "calibration": pd.DataFrame(calibration_results),
        "diagnostic_summary": pd.DataFrame(summary_results),
    }


def run_diagnostics(source, output_dir):
    data = pd.read_csv(source, dtype={"learner_id": str})

    train = data[data["partition"] == "train"]
    validation = data[data["partition"] == "validation"]

    predictions = {}

    for name, candidate in CANDIDATES.items():
        head_a, head_b = train_heads(train, candidate)

        predictions[name] = predict_heads(head_a, head_b, validation)

    tables = diagnostic_tables(validation, predictions)

    output_dir.mkdir(parents=True, exist_ok=True)

    for name, table in tables.items():
        print(f"\n{name.upper()}")
        print(table.round(4).to_string(index=False))
        table.to_csv(
            output_dir / f"validation_{name}.csv",
            index=False,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    run_diagnostics(args.source, args.output_dir)
