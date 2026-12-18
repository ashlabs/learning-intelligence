"""Typed configuration for the Learner Intelligence Service."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class BaseDatabaseSettings(BaseSettings):
    """Shared database connection configuration."""

    model_config = SettingsConfigDict(
        env_prefix="LEARNER_INTELLIGENCE_DB_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 5435
    name: str = "learner_intelligence"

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

    user: str = "learner_intelligence_app"
    app_password: SecretStr

    def connection_url(self) -> URL:
        """Construct the runtime database connection URL."""
        return self.build_connection_url(
            self.user,
            self.app_password,
        )


class SchemaOwnerDatabaseSettings(BaseDatabaseSettings):
    """Database configuration for schema initialization."""

    owner_user: str = "learner_intelligence_owner"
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
        env_prefix="LEARNER_INTELLIGENCE_AUTH_",
        extra="ignore",
    )

    issuer: str = "http://localhost:8080/realms/learning-intelligence"
    audience: str = "learner-intelligence-api"
    jwks_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/certs"
    )
    assessment_client_id: str = "assessment-service"
    assessment_submission_role: str = "submit-verified-interactions"
    delegated_user_client_id: str = "learning-intelligence-web"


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


class PredictiveIntelligenceSettings(BaseSettings):
    """Predictive Intelligence service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="PREDICTIVE_INTELLIGENCE_SERVICE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8004"
    timeout: float = Field(default=5.0, gt=0)

    token_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/token"
    )

    client_id: str = "learner-intelligence-service"
    client_secret: SecretStr | None = None
