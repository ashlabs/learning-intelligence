"""Package the evaluated learning pace model for deployment."""

import argparse
import json
import platform
import shutil
from importlib.metadata import version
from pathlib import Path

import joblib
import pandas as pd
from evaluate_test import FROZEN_DATA_SHA256, sha256
from models import FEATURES, predict_heads

MODEL_VERSION = "learning-pace-1.0.0"
FEATURE_SCHEMA_VERSION = "1.0.0"

EXPECTED_MODEL_SHA256 = "690cb642d8c42ea1dde550c72e80730cd5b28fe04395733521d13a56406b1e47"

RAW_DATASET_SHA256 = "162ef8d2d28bcbfea6591a282994062bd8d5eaa00636544292a0d268dca6e5da"

DEPENDENCIES = (
    "numpy",
    "pandas",
    "scipy",
    "scikit-learn",
    "joblib",
    "threadpoolctl",
)


def smoke_test(model_path, supported_skills):
    model = joblib.load(model_path)

    for head in model.values():
        if list(head.classes_) != [0, 1]:
            raise ValueError("Unexpected model classes")

        if list(head.feature_names_in_) != FEATURES:
            raise ValueError("Feature schema mismatch")

    features = pd.DataFrame(
        [
            {
                "skill_code": skill,
                "eligible_opportunities": 5,
                "eligible_accuracy": 0.4,
                "current_streak": streak,
                "eligible_fraction": 5 / 6,
            }
            for skill in supported_skills
            for streak in (0, 1, 2)
        ]
    )

    p3, p5 = predict_heads(
        model["head_a"],
        model["head_b"],
        features,
    )

    if not ((p3 >= 0) & (p5 <= 1) & (p5 >= p3)).all():
        raise ValueError("Invalid model predictions")

    print(f"Smoke test passed: {len(features)} prediction scenarios")


def package_release(data_dir, release_dir):
    source = data_dir / "candidate_model.joblib"

    decision = json.loads(
        (data_dir / "test_release_gate.json").read_text(encoding="utf-8")
    )

    if not decision["overall_gate_pass"]:
        raise ValueError("Model failed release evaluation")

    if decision["candidate"] != "gradient_boosting":
        raise ValueError("Unexpected release candidate")

    if decision["dataset_sha256"] != FROZEN_DATA_SHA256:
        raise ValueError("Dataset provenance mismatch")

    if (
        sha256(source) != EXPECTED_MODEL_SHA256
        or decision["model_sha256"] != EXPECTED_MODEL_SHA256
    ):
        raise ValueError("Evaluated model checksum mismatch")

    if release_dir.exists():
        raise FileExistsError("Release already exists")

    smoke_test(source, decision["supported_skills"])

    manifest = {
        "model_version": MODEL_VERSION,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "model_file": "model.joblib",
        "model_sha256": EXPECTED_MODEL_SHA256,
        "model_family": "gradient_boosting",
        "architecture": "two_stage_conditional_probability",
        "prediction_horizons": [3, 5],
        "features": FEATURES,
        "supported_skills": decision["supported_skills"],
        "unsupported_skills": decision["unsupported_skills"],
        "training_domain": {
            "minimum_eligible_opportunities": 3,
            "requires_eligible_latest_evidence": True,
            "requires_no_prior_criterion_attainment": True,
        },
        "provenance": {
            "dataset": "skill_builder_data_corrected_collapsed.csv",
            "raw_dataset_sha256": RAW_DATASET_SHA256,
            "partitioned_dataset_sha256": FROZEN_DATA_SHA256,
            "random_seed": 42,
        },
        "runtime": {
            "python": platform.python_version(),
            "dependencies": {package: version(package) for package in DEPENDENCIES},
        },
        "evaluation": {
            "overall_gate_pass": True,
            "held_out_learners": 261,
            "overall_metrics": pd.read_csv(
                data_dir / "test_overall_metrics.csv"
            ).to_dict(orient="records"),
            "diagnostic_summary": pd.read_csv(
                data_dir / "test_diagnostic_summary.csv"
            ).to_dict(orient="records"),
            "skill_metrics": pd.read_csv(data_dir / "test_skill_metrics.csv").to_dict(
                orient="records"
            ),
        },
    }

    release_dir.mkdir(parents=True)

    destination = release_dir / "model.joblib"
    shutil.copyfile(source, destination)

    if sha256(destination) != EXPECTED_MODEL_SHA256:
        raise ValueError("Packaged model checksum mismatch")

    (release_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    smoke_test(destination, decision["supported_skills"])

    print(f"Model version: {MODEL_VERSION}")
    print(f"Supported skills: {len(decision['supported_skills'])}")
    print(f"Release directory: {release_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path, required=True)
    args = parser.parse_args()

    package_release(args.data_dir, args.release_dir)
