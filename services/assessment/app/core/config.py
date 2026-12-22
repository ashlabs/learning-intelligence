"""Typed configuration for the Assessment Service."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class BaseDatabaseSettings(BaseSettings):
    """Shared database connection configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ASSESSMENT_DB_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 5436
    name: str = "assessment"

    def build_connection_url(
        self,
        username: str,
        password: SecretStr,
    ) -> URL:
        """Construct a database connection URL."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=username,
            password=password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class DatabaseSettings(BaseDatabaseSettings):
    """Runtime application database configuration."""

    user: str = "assessment_app"
    app_password: SecretStr

    def connection_url(self) -> URL:
        """Construct the runtime database connection URL."""
        return self.build_connection_url(
            self.user,
            self.app_password,
        )


class SchemaOwnerDatabaseSettings(BaseDatabaseSettings):
    """Database configuration for schema initialization."""

    owner_user: str = "assessment_owner"
    owner_password: SecretStr

    def connection_url(self) -> URL:
        """Construct the schema owner database connection URL."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.owner_user,
            password=self.owner_password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class AuthenticationSettings(BaseSettings):
    """OIDC access token validation configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ASSESSMENT_AUTH_",
        extra="ignore",
    )

    issuer: str = "http://localhost:8080/realms/learning-intelligence"
    audience: str = "assessment-api"
    jwks_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/certs"
    )
    web_client_id: str = "learning-intelligence-web"


class IdentityProfileSettings(BaseSettings):
    """Identity and Profile service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_PROFILE_SERVICE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8001"
    timeout: float = Field(default=5.0, gt=0)


class CurriculumIntelligenceSettings(BaseSettings):
    """Curriculum Intelligence service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="CURRICULUM_INTELLIGENCE_SERVICE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8002"
    timeout: float = Field(default=5.0, gt=0)


class AssessmentGenerationSettings(BaseSettings):
    """Configuration for assessment-specific LLM generation."""

    model_config = SettingsConfigDict(
        env_prefix="ASSESSMENT_GENERATION_",
        extra="ignore",
    )

    base_url: str = "http://localhost:11434"
    model: str = "gemma4:12b-mlx"
    timeout_seconds: float = Field(default=120, gt=0)
    context_window: int = Field(default=16384, gt=0)
    max_output_tokens: int = Field(default=2048, gt=0)
    temperature: float = Field(default=0.2, ge=0, le=2)
    seed: int = 42
    thinking: bool = False
    max_corrective_retries: int = Field(default=2, ge=0, le=5)


class EvidenceSubmissionSettings(BaseSettings):
    """Learner Intelligence evidence submission configuration."""

    model_config = SettingsConfigDict(
        env_prefix="ASSESSMENT_EVIDENCE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8003"

    token_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/token"
    )

    client_id: str = "assessment-service"
    client_secret: SecretStr | None = None
    timeout: float = Field(default=15.0, gt=0)


class MessagingSettings(BaseSettings):
    """RabbitMQ connection and messaging configuration."""

    model_config = SettingsConfigDict(
        env_prefix="RABBITMQ_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 5672
    user: str = "learning_intelligence"
    password: SecretStr
    virtual_host: str = "learning-intelligence"
    exchange: str = "learning-intelligence.events"

    heartbeat: int = 60
    blocked_connection_timeout: int = 30
    connection_attempts: int = 3
    retry_delay: int = 5


class OutboxWorkerSettings(BaseSettings):
    """Configuration for continuous outbox processing."""

    model_config = SettingsConfigDict(
        env_prefix="OUTBOX_",
        extra="ignore",
    )

    polling_interval: float = Field(default=1.0, gt=0)
    retry_interval: float = Field(default=5.0, gt=0)
