import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.model_runtime import ModelRuntime

RELEASE = Path(__file__).resolve().parents[3] / "ml/learning_pace/releases/1.0.0"


def test_load_evaluated_model():
    runtime = ModelRuntime.load(RELEASE)

    assert runtime.model_version == "learning-pace-1.0.0"
    assert len(runtime.supported_skills) == 7
    assert "MATH-008" not in runtime.supported_skills


def test_corrupted_artifact_rejected(tmp_path):
    shutil.copyfile(
        RELEASE / "manifest.json",
        tmp_path / "manifest.json",
    )

    (tmp_path / "model.joblib").write_bytes(b"corrupted model")

    with pytest.raises(ValueError, match="checksum mismatch"):
        ModelRuntime.load(tmp_path)


def test_model_available(monkeypatch):
    monkeypatch.setenv(
        "PREDICTIVE_INTELLIGENCE_MODEL_DIRECTORY",
        str(RELEASE),
    )

    with TestClient(create_app()) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200


def test_model_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "PREDICTIVE_INTELLIGENCE_MODEL_DIRECTORY",
        str(tmp_path),
    )

    with TestClient(create_app()) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503
