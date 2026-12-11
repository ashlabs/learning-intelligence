"""PostgreSQL-backed tests for learning preference atomicity."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountStatus
from app.models.learner_access import LearnerRole
from app.models.learning_preferences import LearningPreferences
from app.models.outbox_event import OutboxEvent
from app.schemas.events import EventType
from app.schemas.learning_preferences import LearningPreferencesWrite
from app.services.learner import create_learner
from app.services.learning_preferences import (
    delete_preferences,
    patch_preferences,
    replace_preferences,
)
from app.services.outbox import record_event


@pytest.fixture
def account(database_session):
    """Persist an isolated active test account."""
    account = Account(
        identity_provider_issuer="https://test.example.com",
        identity_provider_subject=str(uuid4()),
        status=AccountStatus.ACTIVE,
    )

    database_session.add(account)
    database_session.commit()

    return account


@pytest.fixture
def learner(database_session, account):
    """Create an authorized test learner."""
    return create_learner(
        session=database_session,
        account=account,
        display_name="Integration Test Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        role=LearnerRole.PARENT,
    )


def get_preference_events(session, learner_id):
    """Retrieve preference events for the test learner."""
    events = session.scalars(
        select(OutboxEvent).where(
            OutboxEvent.event_type == EventType.LEARNING_PREFERENCES_UPDATED.value
        )
    ).all()

    return [event for event in events if event.payload["data"]["learner_id"] == str(learner_id)]


def test_preference_creation_persists_event(database_session, account, learner):
    preferences = replace_preferences(
        database_session,
        account,
        learner.learner_id,
        LearningPreferencesWrite(
            preferred_session_duration=30,
            preferred_sessions_per_week=5,
        ),
    )

    preference_id = preferences.preference_id

    database_session.expire_all()

    persisted = database_session.get(LearningPreferences, preference_id)

    assert persisted is not None
    assert persisted.preferred_session_duration == 30

    events = get_preference_events(database_session, learner.learner_id)

    assert len(events) == 1
    assert events[0].published_at is None


def test_preference_patch_persists_event(database_session, account, learner):
    preferences = replace_preferences(
        database_session,
        account,
        learner.learner_id,
        LearningPreferencesWrite(
            preferred_session_duration=30,
            preferred_sessions_per_week=5,
        ),
    )

    preference_id = preferences.preference_id

    patch_preferences(
        database_session,
        account,
        learner.learner_id,
        LearningPreferencesWrite(preferred_session_duration=45),
    )

    database_session.expire_all()

    persisted = database_session.get(LearningPreferences, preference_id)

    assert persisted.preferred_session_duration == 45
    assert persisted.preferred_sessions_per_week == 5

    assert len(get_preference_events(database_session, learner.learner_id)) == 2


def test_preference_deletion_persists_event(database_session, account, learner):
    preferences = replace_preferences(
        database_session,
        account,
        learner.learner_id,
        LearningPreferencesWrite(preferred_session_duration=30),
    )

    preference_id = preferences.preference_id

    delete_preferences(
        database_session,
        account,
        learner.learner_id,
    )

    database_session.expire_all()

    assert database_session.get(LearningPreferences, preference_id) is None

    assert len(get_preference_events(database_session, learner.learner_id)) == 2


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_preference_event_failure_rolls_back(database_session, account, learner, operation):
    preferences = replace_preferences(
        database_session,
        account,
        learner.learner_id,
        LearningPreferencesWrite(preferred_session_duration=30),
    )

    preference_id = preferences.preference_id
    captured = {}

    def record_then_fail(session, event_type, data):
        event = record_event(session, event_type, data)

        captured["event_id"] = event.event_id

        session.flush()

        raise RuntimeError("Simulated preference event failure")

    with (
        patch(
            "app.services.learning_preferences.record_event",
            side_effect=record_then_fail,
        ),
        pytest.raises(
            RuntimeError,
            match="Simulated preference event failure",
        ),
    ):
        if operation == "update":
            patch_preferences(
                database_session,
                account,
                learner.learner_id,
                LearningPreferencesWrite(preferred_session_duration=45),
            )
        else:
            delete_preferences(
                database_session,
                account,
                learner.learner_id,
            )

    database_session.expire_all()

    persisted = database_session.get(LearningPreferences, preference_id)

    assert persisted is not None
    assert persisted.preferred_session_duration == 30

    assert database_session.get(OutboxEvent, captured["event_id"]) is None

    assert len(get_preference_events(database_session, learner.learner_id)) == 1
