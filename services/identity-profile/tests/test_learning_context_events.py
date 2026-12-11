"""Tests for transactional learning context lifecycle events."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.learning_context import (
    LearningContext,
    LearningContextStatus,
)
from app.schemas.events import EventType
from app.schemas.learning_context import LearningContextUpdate
from app.services.learning_context import update_learning_context

LEARNER_ID = uuid4()
CONTEXT_ID = uuid4()
ACCOUNT_ID = uuid4()

SERVICE = "app.services.learning_context"


@pytest.fixture
def account():
    return Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )


@pytest.fixture
def learner():
    return Learner(
        learner_id=LEARNER_ID,
        status=LearnerStatus.ACTIVE,
    )


@pytest.fixture
def context():
    return LearningContext(
        context_id=CONTEXT_ID,
        learner_id=LEARNER_ID,
        display_name="School Mathematics",
        status=LearningContextStatus.ACTIVE,
    )


@pytest.mark.parametrize(
    ("initial_status", "target_status", "expected_event"),
    [
        (
            LearningContextStatus.ACTIVE,
            LearningContextStatus.ARCHIVED,
            EventType.LEARNING_CONTEXT_ARCHIVED,
        ),
        (
            LearningContextStatus.ARCHIVED,
            LearningContextStatus.ACTIVE,
            EventType.LEARNING_CONTEXT_RESTORED,
        ),
    ],
)
def test_context_lifecycle_event(
    account,
    learner,
    context,
    initial_status,
    target_status,
    expected_event,
):
    session = MagicMock()
    context.status = initial_status

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.get_learning_context",
            return_value=context,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        result = update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(status=target_status),
        )

    assert result.status == target_status

    event.assert_called_once_with(
        session,
        expected_event,
        {
            "learner_id": LEARNER_ID,
            "context_id": CONTEXT_ID,
        },
    )

    session.commit.assert_called_once()
    session.rollback.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        LearningContextStatus.ACTIVE,
        LearningContextStatus.ARCHIVED,
    ],
)
def test_repeated_context_status_no_event(account, learner, context, status):
    session = MagicMock()
    context.status = status

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.get_learning_context",
            return_value=context,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(status=status),
        )

    event.assert_not_called()


def test_context_profile_update_no_event(account, learner, context):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.get_learning_context",
            return_value=context,
        ),
        patch(f"{SERVICE}.record_event") as event,
    ):
        update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(display_name="Updated Mathematics"),
        )

    assert context.display_name == "Updated Mathematics"
    event.assert_not_called()
    session.commit.assert_called_once()


def test_archived_learner_prevents_context_event(account, learner):
    session = MagicMock()
    learner.status = LearnerStatus.ARCHIVED

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(ValueError),
    ):
        update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(status=LearningContextStatus.ARCHIVED),
        )

    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_inaccessible_context_no_event(account, learner):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.get_learning_context",
            return_value=None,
        ),
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(LookupError),
    ):
        update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(status=LearningContextStatus.ARCHIVED),
        )

    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_context_event_failure_prevents_commit(account, learner, context):
    session = MagicMock()

    with (
        patch(
            f"{SERVICE}.get_learner",
            return_value=learner,
        ),
        patch(
            f"{SERVICE}.get_learning_context",
            return_value=context,
        ),
        patch(
            f"{SERVICE}.record_event",
            side_effect=RuntimeError("Event creation failed"),
        ),
        pytest.raises(RuntimeError),
    ):
        update_learning_context(
            session,
            account,
            LEARNER_ID,
            CONTEXT_ID,
            LearningContextUpdate(status=LearningContextStatus.ARCHIVED),
        )

    session.commit.assert_not_called()
    session.rollback.assert_called_once()
