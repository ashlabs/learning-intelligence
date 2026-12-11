"""PostgreSQL-backed tests for context lifecycle atomicity."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountStatus
from app.models.learner_access import LearnerRole
from app.models.learning_context import (
    LearningContext,
    LearningContextStatus,
    LearningContextType,
)
from app.models.outbox_event import OutboxEvent
from app.schemas.events import EventType
from app.schemas.learning_context import LearningContextUpdate
from app.services.learner import create_learner
from app.services.learning_context import (
    create_learning_context,
    update_learning_context,
)
from app.services.outbox import record_event


@pytest.fixture
def account(database_session):
    """Persist an isolated test account."""
    account = Account(
        identity_provider_issuer="https://test.example.com",
        identity_provider_subject=str(uuid4()),
        status=AccountStatus.ACTIVE,
    )

    database_session.add(account)
    database_session.commit()

    return account


@pytest.fixture
def context(database_session, account):
    """Create a learner and context through domain services."""
    learner = create_learner(
        session=database_session,
        account=account,
        display_name="Integration Test Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        role=LearnerRole.PARENT,
    )

    return create_learning_context(
        session=database_session,
        account=account,
        learner_id=learner.learner_id,
        display_name="School Mathematics",
        context_type=LearningContextType.SCHOOL,
    )


@pytest.mark.parametrize(
    ("target_status", "event_type"),
    [
        (
            LearningContextStatus.ARCHIVED,
            EventType.LEARNING_CONTEXT_ARCHIVED,
        ),
        (
            LearningContextStatus.ACTIVE,
            EventType.LEARNING_CONTEXT_RESTORED,
        ),
    ],
)
def test_context_transition_persists_event(
    database_session,
    account,
    context,
    target_status,
    event_type,
):
    learner_id = context.learner_id
    context_id = context.context_id

    if target_status == LearningContextStatus.ACTIVE:
        update_learning_context(
            database_session,
            account,
            learner_id,
            context_id,
            LearningContextUpdate(status=LearningContextStatus.ARCHIVED),
        )

    update_learning_context(
        database_session,
        account,
        learner_id,
        context_id,
        LearningContextUpdate(status=target_status),
    )

    database_session.expire_all()

    persisted = database_session.get(LearningContext, context_id)

    assert persisted.status == target_status

    events = database_session.scalars(
        select(OutboxEvent).where(OutboxEvent.event_type == event_type.value)
    ).all()

    matching_events = [
        event for event in events if event.payload["data"]["context_id"] == str(context_id)
    ]

    assert len(matching_events) == 1

    event = matching_events[0]

    assert event.payload["data"]["learner_id"] == str(learner_id)
    assert event.published_at is None


def test_context_event_failure_rolls_back_status(
    database_session,
    account,
    context,
):
    learner_id = context.learner_id
    context_id = context.context_id
    captured = {}

    def record_then_fail(session, event_type, data):
        event = record_event(session, event_type, data)

        captured["event_id"] = event.event_id

        session.flush()

        raise RuntimeError("Simulated context event failure")

    with (
        patch(
            "app.services.learning_context.record_event",
            side_effect=record_then_fail,
        ),
        pytest.raises(
            RuntimeError,
            match="Simulated context event failure",
        ),
    ):
        update_learning_context(
            database_session,
            account,
            learner_id,
            context_id,
            LearningContextUpdate(status=LearningContextStatus.ARCHIVED),
        )

    database_session.expire_all()

    persisted = database_session.get(LearningContext, context_id)

    assert persisted.status == LearningContextStatus.ACTIVE

    assert database_session.get(OutboxEvent, captured["event_id"]) is None
