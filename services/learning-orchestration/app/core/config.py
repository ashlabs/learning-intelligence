"""Learning orchestration configuration."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthenticationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORCHESTRATION_AUTH_",
        extra="ignore",
    )

    issuer: str = "http://localhost:8080/realms/learning-intelligence"
    audience: str = "learning-orchestration-api"
    jwks_url: str = (
        "http://localhost:8080/realms/learning-intelligence"
        "/protocol/openid-connect/certs"
    )
    web_client_id: str = "learning-intelligence-web"


class IdentityProfileSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_PROFILE_SERVICE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8001"
    timeout: float = 5.0


class OrchestrationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORCHESTRATION_",
        extra="ignore",
    )

    curriculum_url: str = "http://127.0.0.1:8002"
    learner_url: str = "http://127.0.0.1:8003"
    assessment_url: str = "http://127.0.0.1:8005"
    ollama_url: str = "http://localhost:11434"

    model: str = "gemma4:12b-mlx"
    timeout: float = 10.0
    model_timeout: float = 20.0
