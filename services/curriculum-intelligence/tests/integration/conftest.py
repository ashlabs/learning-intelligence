"""Isolated PostgreSQL integration test fixtures."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings


@pytest.fixture(scope="session")
def integration_engine():
    """Connect exclusively to the integration test database."""
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("PostgreSQL integration tests disabled")

    settings = DatabaseSettings()

    if settings.name != "curriculum_intelligence_test":
        pytest.fail("Integration tests require the test database")

    engine = create_engine(
        settings.connection_url(),
        pool_pre_ping=True,
    )

    try:
        with engine.connect() as connection:
            database = connection.scalar(text("SELECT current_database()"))
            assert database == "curriculum_intelligence_test"

        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def database_session(integration_engine):
    """Isolate test data within a rolled-back transaction."""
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
