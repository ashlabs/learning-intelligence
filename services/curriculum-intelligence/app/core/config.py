"""Typed configuration for the Curriculum Intelligence Service."""

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class BaseDatabaseSettings(BaseSettings):
    """Shared database connection configuration."""

    model_config = SettingsConfigDict(
        env_prefix="CURRICULUM_INTELLIGENCE_DB_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 5434
    name: str = "curriculum_intelligence"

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

    user: str = "curriculum_intelligence_app"
    app_password: SecretStr

    def connection_url(self) -> URL:
        """Construct the runtime database connection URL."""
        return self.build_connection_url(
            self.user,
            self.app_password,
        )


class SchemaOwnerDatabaseSettings(BaseDatabaseSettings):
    """Database configuration for schema initialization."""

    owner_user: str = "curriculum_intelligence_owner"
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
        env_prefix="CURRICULUM_INTELLIGENCE_AUTH_",
        extra="ignore",
    )

    issuer: str = "http://localhost:8080/realms/learning-intelligence"
    audience: str = "curriculum-intelligence-api"
    jwks_url: str = (
        "http://localhost:8080/realms/learning-intelligence/protocol/openid-connect/certs"
    )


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


class IdentityProfileSettings(BaseSettings):
    """Identity and Profile service connection configuration."""

    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_PROFILE_SERVICE_",
        extra="ignore",
    )

    base_url: str = "http://127.0.0.1:8001"
    timeout: float = Field(default=5.0, gt=0)


class DocumentStorageSettings(BaseSettings):
    """Configuration for curriculum document storage."""

    model_config = SettingsConfigDict(
        env_prefix="CURRICULUM_STORAGE_",
        extra="ignore",
    )

    directory: str = "./data/documents"
    max_file_size_bytes: int = Field(
        default=20 * 1024 * 1024,
        gt=0,
    )


class CurriculumGenerationSettings(BaseSettings):
    """Configuration for curriculum intelligence generation."""

    model_config = SettingsConfigDict(
        env_prefix="CURRICULUM_GENERATION_",
        extra="ignore",
    )

    provider: Literal["ollama"] = "ollama"
    base_url: str = "http://localhost:11434"
    model: str = "gemma4:12b-mlx"
    timeout_seconds: float = Field(default=600, gt=0)
    context_window: int = Field(default=16384, gt=0)
    max_output_tokens: int = Field(default=8192, gt=0)
    temperature: float = Field(default=0.0, ge=0, le=2)
    seed: int = 42
    thinking: bool = False
    max_corrective_retries: int = Field(default=2, ge=0, le=5)
    prerequisite_batch_size: int = Field(default=10, gt=0)
    prerequisite_max_graph_retries: int = Field(default=2, ge=0, le=5)
    skill_mapping_batch_size: int = Field(default=10, gt=0)
