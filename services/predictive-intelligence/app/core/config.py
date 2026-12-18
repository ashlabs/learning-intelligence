"""Typed Predictive Intelligence configuration."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PREDICTIVE_INTELLIGENCE_MODEL_",
        extra="ignore",
    )

    directory: Path = Path("../../ml/learning_pace/releases/1.0.0")


class AuthenticationSettings(BaseSettings):
    """OIDC access token validation configuration."""

    model_config = SettingsConfigDict(
        env_prefix="PREDICTIVE_INTELLIGENCE_AUTH_",
        extra="ignore",
    )

    issuer: str = "http://localhost:8080/realms/learning-intelligence"
    audience: str = "predictive-intelligence-api"
    jwks_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/certs"
    )

    learner_intelligence_client_id: str = "learner-intelligence-service"
    prediction_role: str = "predict-learning-pace"
