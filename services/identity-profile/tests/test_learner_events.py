"""Tests for transactional learner lifecycle events."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.schemas.events import EventType
from app.schemas.learner import LearnerUpdate
from app.services.learner import update_learner

LEARNER_ID = uuid4()
ACCOUNT_ID = uuid4()
SERVICE = "app.services.learner"


@pytest.fixture
def account():
    """Construct an active account."""
    return Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )


@pytest.fixture
def learner():
    """Construct an active learner."""
    return Learner(
        learner_id=LEARNER_ID,
        display_name="Test Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        status=LearnerStatus.ACTIVE,
    )


@pytest.mark.parametrize(
    ("initial_status", "target_status", "expected_event"),
    [
        (
            LearnerStatus.ACTIVE,
            LearnerStatus.ARCHIVED,
            EventType.LEARNER_ARCHIVED,
        ),
        (
            LearnerStatus.ARCHIVED,
            LearnerStatus.ACTIVE,
            EventType.LEARNER_RESTORED,
        ),
    ],
)
def test_lifecycle_event(
    account,
    learner,
    initial_status,
    target_status,
    expected_event,
):
    session = MagicMock()
    learner.status = initial_status

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(f"{SERVICE}.validate_lifecycle_permission"),
        patch(f"{SERVICE}.record_event") as event,
    ):
        result = update_learner(
            session,
            account,
            LEARNER_ID,
            LearnerUpdate(status=target_status),
        )

    assert result.status == target_status

    event.assert_called_once_with(
        session,
        expected_event,
        {"learner_id": LEARNER_ID},
    )

    session.commit.assert_called_once()
    session.rollback.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [LearnerStatus.ACTIVE, LearnerStatus.ARCHIVED],
)
def test_repeated_status_does_not_generate_event(account, learner, status):
    session = MagicMock()
    learner.status = status

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(f"{SERVICE}.validate_lifecycle_permission"),
        patch(f"{SERVICE}.record_event") as event,
    ):
        update_learner(
            session,
            account,
            LEARNER_ID,
            LearnerUpdate(status=status),
        )

    event.assert_not_called()


def test_profile_update_does_not_generate_event(account, learner):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        update_learner(
            session,
            account,
            LEARNER_ID,
            LearnerUpdate(display_name="Updated Learner"),
        )

    assert learner.display_name == "Updated Learner"
    event.assert_not_called()
    session.commit.assert_called_once()


def test_unauthorized_transition_does_not_generate_event(account, learner):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.validate_lifecycle_permission",
            side_effect=PermissionError("Access denied"),
        ),
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(PermissionError),
    ):
        update_learner(
            session,
            account,
            LEARNER_ID,
            LearnerUpdate(status=LearnerStatus.ARCHIVED),
        )

    assert learner.status == LearnerStatus.ACTIVE
    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_event_failure_prevents_commit(account, learner):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(f"{SERVICE}.validate_lifecycle_permission"),
        patch(
            f"{SERVICE}.record_event",
            side_effect=RuntimeError("Event creation failed"),
        ),
        pytest.raises(RuntimeError),
    ):
        update_learner(
            session,
            account,
            LEARNER_ID,
            LearnerUpdate(status=LearnerStatus.ARCHIVED),
        )

    session.commit.assert_not_called()
    session.rollback.assert_called_once()
