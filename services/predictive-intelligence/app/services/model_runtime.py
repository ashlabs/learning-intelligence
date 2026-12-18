"""Load and execute a trusted learning pace model release."""

import hashlib
import json
import platform
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

FEATURES = [
    "skill_code",
    "current_streak",
    "eligible_opportunities",
    "eligible_accuracy",
    "eligible_fraction",
]

FEATURE_SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class ModelRuntime:
    manifest: dict[str, Any]
    head_a: Any
    head_b: Any

    @property
    def supported_skills(self) -> tuple[str, ...]:
        return tuple(self.manifest["supported_skills"])

    @property
    def model_version(self) -> str:
        return self.manifest["model_version"]

    @classmethod
    def load(cls, directory: Path) -> ModelRuntime:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))

        if (
            manifest["feature_schema_version"] != FEATURE_SCHEMA_VERSION
            or manifest["features"] != FEATURES
            or manifest["prediction_horizons"] != [3, 5]
            or manifest["model_file"] != "model.joblib"
            or manifest["model_family"] != "gradient_boosting"
        ):
            raise ValueError("Incompatible model manifest")

        if manifest["runtime"]["python"] != platform.python_version():
            raise ValueError("Python runtime version mismatch")

        for package, expected in manifest["runtime"]["dependencies"].items():
            if version(package) != expected:
                raise ValueError(f"Model dependency version mismatch: {package}")

        model_path = directory / "model.joblib"

        with model_path.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()

        if checksum != manifest["model_sha256"]:
            raise ValueError("Model artifact checksum mismatch")

        model = joblib.load(model_path)

        for head in (model["head_a"], model["head_b"]):
            if list(head.classes_) != [0, 1] or list(head.feature_names_in_) != FEATURES:
                raise ValueError("Incompatible model schema")

        runtime = cls(
            manifest=manifest,
            head_a=model["head_a"],
            head_b=model["head_b"],
        )

        if not runtime.supported_skills:
            raise ValueError("Model supports no canonical skills")

        runtime.smoke_test()

        return runtime

    def predict(self, features: dict) -> tuple[float, float]:
        if features["skill_code"] not in self.supported_skills:
            raise ValueError("Unsupported skill")

        frame = pd.DataFrame([features], columns=FEATURES)

        p3 = float(self.head_a.predict_proba(frame)[0, 1])
        conditional_p45 = float(self.head_b.predict_proba(frame)[0, 1])

        if not 0 <= p3 <= 1 or not 0 <= conditional_p45 <= 1:
            raise ValueError("Invalid model probabilities")

        p5 = p3 + (1 - p3) * conditional_p45

        if not 0 <= p3 <= p5 <= 1:
            raise ValueError("Invalid prediction horizons")

        return p3, p5

    def smoke_test(self) -> None:
        for skill in self.supported_skills:
            for streak in (0, 1, 2):
                self.predict(
                    {
                        "skill_code": skill,
                        "current_streak": streak,
                        "eligible_opportunities": 5,
                        "eligible_accuracy": 0.4,
                        "eligible_fraction": 5 / 6,
                    }
                )
