"""Authenticated Predictive Intelligence service client."""

from dataclasses import asdict
from typing import Literal

import httpx2
from pydantic import BaseModel, Field

from app.core.config import PredictiveIntelligenceSettings
from app.schemas.learning_pace import PredictiveInferenceResponse
from app.services.learning_pace import LearningPaceFeatures


class PredictiveIntelligenceUnavailableError(Exception):
    """Prediction could not be obtained or verified."""


class ServiceAccessToken(BaseModel):
    access_token: str = Field(min_length=1)
    token_type: Literal["Bearer"]


def obtain_service_token(
    settings: PredictiveIntelligenceSettings,
) -> str:
    if settings.client_secret is None or not settings.client_secret.get_secret_value():
        raise PredictiveIntelligenceUnavailableError("Prediction credentials unavailable")

    try:
        response = httpx2.post(
            settings.token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": settings.client_id,
                "client_secret": settings.client_secret.get_secret_value(),
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

        if response.status_code != 200:
            raise PredictiveIntelligenceUnavailableError("Service authentication failed")

        return ServiceAccessToken.model_validate(response.json()).access_token

    except httpx2.RequestError, ValueError:
        raise PredictiveIntelligenceUnavailableError("Service authentication unavailable") from None


def request_learning_pace_prediction(
    features: LearningPaceFeatures,
    settings: PredictiveIntelligenceSettings,
) -> PredictiveInferenceResponse:
    token = obtain_service_token(settings)

    payload = {
        "feature_schema_version": "1.0.0",
        "horizons": [3, 5],
        **asdict(features),
    }

    try:
        response = httpx2.post(
            f"{settings.base_url.rstrip('/')}/api/v1/internal/learning-pace/predict",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

        if response.status_code != 200:
            raise PredictiveIntelligenceUnavailableError("Predictive Intelligence unavailable")

        return PredictiveInferenceResponse.model_validate(response.json())

    except httpx2.RequestError, ValueError:
        raise PredictiveIntelligenceUnavailableError("Invalid or unavailable prediction") from None
