"""Isolated PostgreSQL integration test fixtures."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings


@pytest.fixture(scope="session")
def integration_engine():
    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        pytest.skip("PostgreSQL integration tests disabled")

    settings = DatabaseSettings()

    if settings.name != "assessment_test":
        pytest.fail("Integration tests require assessment_test")

    engine = create_engine(
        settings.connection_url(),
        pool_pre_ping=True,
    )

    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT current_database()")) == "assessment_test"

        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def database_session(integration_engine):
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
