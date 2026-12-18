from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import learner_skill
from app.api.dependencies import get_verified_learner
from app.database.dependencies import get_database_session
from app.integrations.predictive_intelligence import (
    PredictiveIntelligenceUnavailableError,
)
from app.schemas.learning_pace import PredictiveInferenceResponse
from app.services.learning_pace import (
    LearningPaceFeatures,
    LearningPaceSnapshot,
)

LEARNER_ID = uuid4()
STATE_ID = uuid4()

URL = f"/api/v1/learners/{LEARNER_ID}/skills/MATH-001/prediction"

FEATURES = LearningPaceFeatures(
    skill_code="MATH-001",
    eligible_opportunities=5,
    eligible_accuracy=0.4,
    current_streak=1,
    eligible_fraction=0.8,
)


@pytest.fixture
def api():
    application = FastAPI()
    application.include_router(learner_skill.router)

    session = SimpleNamespace(rollback=Mock())

    application.dependency_overrides[get_verified_learner] = lambda: SimpleNamespace(
        learner_id=LEARNER_ID
    )

    application.dependency_overrides[get_database_session] = lambda: session

    with TestClient(application) as client:
        yield client, session


@pytest.mark.parametrize(
    "reason",
    [
        "no_evidence",
        "no_eligible_evidence",
        "insufficient_eligible_opportunities",
        "criterion_already_attained",
        "latest_evidence_ineligible",
    ],
)
def test_inapplicable_prediction(api, monkeypatch, reason):
    client, _ = api

    monkeypatch.setattr(
        learner_skill,
        "load_prediction_snapshot",
        Mock(
            return_value=LearningPaceSnapshot(
                skill_code="MATH-001",
                state_id=STATE_ID,
                state_revision=5,
                features=None,
                reason=reason,
            )
        ),
    )

    inference = Mock()

    monkeypatch.setattr(
        learner_skill,
        "request_learning_pace_prediction",
        inference,
    )

    result = client.get(URL)

    assert result.status_code == 200
    assert result.json()["status"] == "not_applicable"
    assert result.json()["reason"] == reason
    assert result.json()["probabilities"] is None

    inference.assert_not_called()


def eligible_snapshot():
    return LearningPaceSnapshot(
        skill_code="MATH-001",
        state_id=STATE_ID,
        state_revision=5,
        features=FEATURES,
        reason=None,
    )


def test_available_prediction(api, monkeypatch):
    client, session = api

    monkeypatch.setattr(
        learner_skill,
        "load_prediction_snapshot",
        Mock(return_value=eligible_snapshot()),
    )

    monkeypatch.setattr(
        learner_skill,
        "request_learning_pace_prediction",
        Mock(
            return_value=PredictiveInferenceResponse.model_validate(
                {
                    "status": "available",
                    "reason": None,
                    "model_version": "learning-pace-1.0.0",
                    "feature_schema_version": "1.0.0",
                    "probabilities": {
                        "within_3": 0.4,
                        "within_5": 0.7,
                    },
                    "limitations": [],
                }
            )
        ),
    )

    result = client.get(URL)

    assert result.status_code == 200
    assert result.json()["state_id"] == str(STATE_ID)
    assert result.json()["state_revision"] == 5
    assert result.json()["probabilities"]["within_5"] == 0.7

    session.rollback.assert_called_once()


def test_unavailable_inference(api, monkeypatch):
    client, _ = api

    monkeypatch.setattr(
        learner_skill,
        "load_prediction_snapshot",
        Mock(return_value=eligible_snapshot()),
    )

    monkeypatch.setattr(
        learner_skill,
        "request_learning_pace_prediction",
        Mock(side_effect=PredictiveIntelligenceUnavailableError()),
    )

    result = client.get(URL)

    assert result.status_code == 200
    assert result.json()["status"] == "unavailable"
    assert result.json()["reason"] == "inference_unavailable"
    assert result.json()["state_revision"] == 5
    assert result.json()["probabilities"] is None


def test_unauthenticated_prediction(api, monkeypatch):
    client, _ = api

    del client.app.dependency_overrides[get_verified_learner]

    snapshot = Mock()

    monkeypatch.setattr(
        learner_skill,
        "load_prediction_snapshot",
        snapshot,
    )

    assert client.get(URL).status_code == 401

    snapshot.assert_not_called()
