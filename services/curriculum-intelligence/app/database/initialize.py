"""Initialize the development database schema."""

from sqlalchemy import create_engine

import app.models  # noqa: F401
from app.core.config import SchemaOwnerDatabaseSettings
from app.database.base import Base

if not Base.metadata.tables:
    raise RuntimeError("No database models registered. Schema initialization aborted.")


def initialize_database() -> None:
    """Create missing tables in the service-owned schema."""
    settings = SchemaOwnerDatabaseSettings()
    engine = create_engine(settings.connection_url())

    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()

    print("Database schema initialized successfully.")


if __name__ == "__main__":
    initialize_database()
