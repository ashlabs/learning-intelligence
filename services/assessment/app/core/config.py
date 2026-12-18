"""Typed configuration for the Assessment Service."""

from pydantic import SecretStr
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
