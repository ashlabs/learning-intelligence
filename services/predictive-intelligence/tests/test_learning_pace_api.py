from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core import security
from app.main import create_app

RELEASE = (
    Path(__file__).resolve().parents[3]
    / "ml/learning_pace/releases/1.0.0"
)

URL = "/api/v1/internal/learning-pace/predict"

PAYLOAD = {
    "feature_schema_version": "1.0.0",
    "horizons": [3, 5],
    "skill_code": "MATH-001",
    "eligible_opportunities": 5,
    "eligible_accuracy": 0.4,
    "current_streak": 1,
    "eligible_fraction": 5 / 6,
}


@pytest.fixture
def signed_token(monkeypatch):
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    jwks_client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(
            key=private_key.public_key()
        )
    )

    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda _: jwks_client,
    )

    settings = security.get_authentication_settings()

    def make_token(**overrides):
        now = datetime.now(timezone.utc)

        claims = {
            "sub": "test-service-account",
            "iss": settings.issuer,
            "aud": settings.audience,
            "typ": "Bearer",
            "azp": settings.learner_intelligence_client_id,
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "resource_access": {
                settings.audience: {
                    "roles": [settings.prediction_role],
                }
            },
        }

        claims.update(overrides)

        return jwt.encode(
            claims,
            private_key,
            algorithm="RS256",
        )

    return make_token


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv(
        "PREDICTIVE_INTELLIGENCE_MODEL_DIRECTORY",
        str(RELEASE),
    )

    with TestClient(create_app()) as test_client:
        yield test_client


def submit(client, token, **overrides):
    return client.post(
        URL,
        json=PAYLOAD | overrides,
        headers={"Authorization": f"Bearer {token}"},
    )


def test_missing_token(client):
    assert client.post(URL, json=PAYLOAD).status_code == 401


def test_invalid_token(client, signed_token):
    assert submit(client, "invalid").status_code == 401


def test_wrong_audience(client, signed_token):
    token = signed_token(aud="another-api")
    assert submit(client, token).status_code == 401


def test_wrong_client(client, signed_token):
    token = signed_token(azp="learning-intelligence-web")
    assert submit(client, token).status_code == 403


def test_missing_role(client, signed_token):
    token = signed_token(resource_access={})
    assert submit(client, token).status_code == 403


def test_prediction(client, signed_token):
    response = submit(client, signed_token())

    assert response.status_code == 200

    result = response.json()
    probabilities = result["probabilities"]

    assert result["status"] == "available"
    assert result["model_version"] == "learning-pace-1.0.0"
    assert (
        0 <= probabilities["within_3"]
        <= probabilities["within_5"] <= 1
    )


def test_unsupported_skill(client, signed_token):
    response = submit(
        client,
        signed_token(),
        skill_code="MATH-008",
    )

    assert response.status_code == 200
    assert response.json()["status"] == "not_applicable"
    assert response.json()["probabilities"] is None


@pytest.mark.parametrize(
    "invalid",
    [
        {"feature_schema_version": "2.0.0"},
        {"horizons": [3, 7]},
        {"eligible_opportunities": 2},
        {"current_streak": 3},
        {"eligible_accuracy": -0.1},
        {"eligible_fraction": 0.0},
        {"skill_code": "invalid"},
        {"learner_id": "unexpected-identifier"},
    ],
)
def test_invalid_features(client, signed_token, invalid):
    response = submit(client, signed_token(), **invalid)
    assert response.status_code == 422


def test_model_unavailable(monkeypatch, tmp_path, signed_token):
    monkeypatch.setenv(
        "PREDICTIVE_INTELLIGENCE_MODEL_DIRECTORY",
        str(tmp_path),
    )

    with TestClient(create_app()) as test_client:
        response = submit(test_client, signed_token())
        assert response.status_code == 503