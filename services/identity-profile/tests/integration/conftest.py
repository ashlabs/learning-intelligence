"""Fixtures for PostgreSQL-backed integration tests."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings


@pytest.fixture(scope="session")
def integration_engine():
    """Connect exclusively to the isolated test database."""
    if os.environ.get("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("Database integration tests are disabled")

    settings = DatabaseSettings()

    if settings.name != "identity_profile_test":
        pytest.fail("Integration tests require identity_profile_test")

    engine = create_engine(
        settings.connection_url(),
        pool_pre_ping=True,
    )

    try:
        with engine.connect() as connection:
            database = connection.scalar(text("SELECT current_database()"))

            if database != "identity_profile_test":
                pytest.fail("Unsafe integration database")

        yield engine

    finally:
        engine.dispose()


@pytest.fixture
def database_session(integration_engine):
    """Provide an isolated database transaction for each test."""
    with integration_engine.connect() as connection:
        transaction = connection.begin()

        session = Session(
            bind=connection,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        try:
            yield session

        finally:
            session.close()
            transaction.rollback()
