"""Verify integration database connectivity and isolation."""

from sqlalchemy import text


def test_integration_database_connection(database_session):
    database = database_session.scalar(text("SELECT current_database()"))

    assert database == "identity_profile_test"


def test_outbox_table_exists(database_session):
    table = database_session.scalar(text("SELECT to_regclass('identity_profile.outbox_events')"))

    assert table is not None
