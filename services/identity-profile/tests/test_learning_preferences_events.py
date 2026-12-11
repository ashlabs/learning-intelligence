"""Tests for transactional learning preference events."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.models.learning_preferences import LearningPreferences
from app.schemas.events import EventType
from app.schemas.learning_preferences import LearningPreferencesWrite
from app.services.learning_preferences import (
    delete_preferences,
    replace_preferences,
)

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()
ACCOUNT_ID = uuid4()

SERVICE = "app.services.learning_preferences"


@pytest.fixture
def account():
    """Construct an active account."""
    return Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )


@pytest.fixture
def preferences():
    """Construct existing learner preferences."""
    return LearningPreferences(
        preference_id=uuid4(),
        learner_id=LEARNER_ID,
        preferred_session_duration=30,
        preferred_sessions_per_week=5,
    )


@pytest.mark.parametrize("context_id", [None, CONTEXT_ID])
def test_create_preferences_event(account, context_id):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=None,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        result = replace_preferences(
            session,
            account,
            LEARNER_ID,
            LearningPreferencesWrite(preferred_session_duration=30),
            context_id,
        )

    assert result.preferred_session_duration == 30

    event.assert_called_once_with(
        session,
        EventType.LEARNING_PREFERENCES_UPDATED,
        {
            "learner_id": LEARNER_ID,
            "context_id": context_id,
        },
    )

    session.commit.assert_called_once()


def test_changed_preferences_generate_event(account, preferences):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=preferences,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        replace_preferences(
            session,
            account,
            LEARNER_ID,
            LearningPreferencesWrite(
                preferred_session_duration=45,
                preferred_sessions_per_week=5,
            ),
        )

    assert preferences.preferred_session_duration == 45
    event.assert_called_once()
    session.commit.assert_called_once()


def test_unchanged_preferences_generate_no_event(account, preferences):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=preferences,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        replace_preferences(
            session,
            account,
            LEARNER_ID,
            LearningPreferencesWrite(
                preferred_session_duration=30,
                preferred_sessions_per_week=5,
            ),
        )

    event.assert_not_called()
    session.commit.assert_called_once()


def test_delete_preferences_event(account, preferences):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=preferences,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        delete_preferences(session, account, LEARNER_ID)

    session.delete.assert_called_once_with(preferences)

    event.assert_called_once_with(
        session,
        EventType.LEARNING_PREFERENCES_UPDATED,
        {
            "learner_id": LEARNER_ID,
            "context_id": None,
        },
    )

    session.commit.assert_called_once()


def test_delete_missing_preferences_no_event(account):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=None,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        delete_preferences(session, account, LEARNER_ID)

    session.delete.assert_not_called()
    event.assert_not_called()


def test_unauthorized_update_no_event(account):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.validate_scope",
            side_effect=PermissionError("Access denied"),
        ),
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(PermissionError),
    ):
        replace_preferences(
            session,
            account,
            LEARNER_ID,
            LearningPreferencesWrite(preferred_session_duration=45),
        )

    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_preference_event_failure_prevents_commit(account):
    session = MagicMock()

    with (
        patch(f"{SERVICE}.validate_scope"),
        patch(
            f"{SERVICE}.get_scope_preferences",
            return_value=None,
        ),
        patch(
            f"{SERVICE}.record_event",
            side_effect=RuntimeError("Event creation failed"),
        ),
        pytest.raises(RuntimeError),
    ):
        replace_preferences(
            session,
            account,
            LEARNER_ID,
            LearningPreferencesWrite(preferred_session_duration=45),
        )

    session.commit.assert_not_called()
    session.rollback.assert_called_once()
