from types import SimpleNamespace

import httpx2
import pytest

from app.core.config import PredictiveIntelligenceSettings
from app.integrations.predictive_intelligence import (
    PredictiveIntelligenceUnavailableError,
    request_learning_pace_prediction,
)
from app.services.learning_pace import LearningPaceFeatures

FEATURES = LearningPaceFeatures(
    skill_code="MATH-001",
    eligible_opportunities=5,
    eligible_accuracy=0.4,
    current_streak=1,
    eligible_fraction=0.8,
)

RESPONSE = {
    "status": "available",
    "reason": None,
    "model_version": "learning-pace-1.0.0",
    "feature_schema_version": "1.0.0",
    "probabilities": {
        "within_3": 0.4,
        "within_5": 0.7,
    },
    "limitations": ["historical_observed_outcomes_only"],
}


def response(payload, status_code=200):
    return SimpleNamespace(
        status_code=status_code,
        json=lambda: payload,
    )


@pytest.fixture
def settings():
    return PredictiveIntelligenceSettings(client_secret="test-secret")


def test_authenticated_prediction(monkeypatch, settings):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))

        if len(calls) == 1:
            return response(
                {
                    "access_token": "test-token",
                    "token_type": "Bearer",
                }
            )

        return response(RESPONSE)

    monkeypatch.setattr(httpx2, "post", post)

    result = request_learning_pace_prediction(FEATURES, settings)

    assert result.probabilities.within_3 == 0.4
    assert len(calls) == 2

    assert calls[0][1]["data"]["grant_type"] == "client_credentials"

    inference = calls[1][1]

    assert inference["headers"]["Authorization"] == "Bearer test-token"

    assert set(inference["json"]) == {
        "feature_schema_version",
        "horizons",
        "skill_code",
        "eligible_opportunities",
        "eligible_accuracy",
        "current_streak",
        "eligible_fraction",
    }


def test_missing_credentials():
    settings = PredictiveIntelligenceSettings(client_secret=None)

    with pytest.raises(PredictiveIntelligenceUnavailableError):
        request_learning_pace_prediction(FEATURES, settings)


def test_authentication_failure(monkeypatch, settings):
    monkeypatch.setattr(
        httpx2,
        "post",
        lambda *args, **kwargs: response({}, 401),
    )

    with pytest.raises(PredictiveIntelligenceUnavailableError):
        request_learning_pace_prediction(FEATURES, settings)


@pytest.mark.parametrize(
    "invalid",
    [
        {"probabilities": {"within_3": 0.8, "within_5": 0.5}},
        {"probabilities": None},
        {"feature_schema_version": "2.0.0"},
    ],
)
def test_invalid_prediction(monkeypatch, settings, invalid):
    responses = iter(
        [
            response(
                {
                    "access_token": "test-token",
                    "token_type": "Bearer",
                }
            ),
            response(RESPONSE | invalid),
        ]
    )

    monkeypatch.setattr(
        httpx2,
        "post",
        lambda *args, **kwargs: next(responses),
    )

    with pytest.raises(PredictiveIntelligenceUnavailableError):
        request_learning_pace_prediction(FEATURES, settings)
