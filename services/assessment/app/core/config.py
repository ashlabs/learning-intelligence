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
