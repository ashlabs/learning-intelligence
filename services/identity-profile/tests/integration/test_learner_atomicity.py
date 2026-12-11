"""PostgreSQL-backed tests for transactional learner creation."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.models.outbox_event import OutboxEvent
from app.schemas.events import EventType
from app.schemas.learner import LearnerUpdate
from app.services.learner import create_learner, update_learner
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


def create_test_learner(database_session, account):
    """Create a learner through the actual domain service."""
    return create_learner(
        session=database_session,
        account=account,
        display_name="Integration Test Learner",
        timezone="America/Los_Angeles",
        preferred_language="en",
        role=LearnerRole.PARENT,
    )


def test_learner_creation_persists_domain_and_event(database_session, account):
    learner = create_test_learner(database_session, account)

    database_session.expire_all()

    persisted_learner = database_session.get(Learner, learner.learner_id)

    access = database_session.scalar(
        select(LearnerAccess).where(
            LearnerAccess.learner_id == learner.learner_id,
            LearnerAccess.account_id == account.account_id,
        )
    )

    events = database_session.scalars(
        select(OutboxEvent).where(OutboxEvent.event_type == EventType.LEARNER_CREATED.value)
    ).all()

    matching_events = [
        event for event in events if event.payload["data"]["learner_id"] == str(learner.learner_id)
    ]

    assert persisted_learner is not None
    assert access is not None
    assert access.role == LearnerRole.PARENT
    assert access.status == LearnerAccessStatus.ACTIVE

    assert len(matching_events) == 1

    event = matching_events[0]

    assert event.published_at is None
    assert event.retry_count == 0
    assert event.payload["event_id"] == str(event.event_id)


def test_event_failure_rolls_back_all_domain_records(database_session, account):
    account_id = account.account_id
    captured = {}

    def record_then_fail(session, event_type, data):
        event = record_event(session, event_type, data)

        captured["learner_id"] = data["learner_id"]
        captured["event_id"] = event.event_id

        # Force pending records into the database before failure.
        session.flush()

        raise RuntimeError("Simulated event creation failure")

    with (
        patch(
            "app.services.learner.record_event",
            side_effect=record_then_fail,
        ),
        pytest.raises(
            RuntimeError,
            match="Simulated event creation failure",
        ),
    ):
        create_test_learner(database_session, account)

    database_session.expire_all()

    assert database_session.get(Learner, captured["learner_id"]) is None

    access = database_session.scalar(
        select(LearnerAccess).where(LearnerAccess.learner_id == captured["learner_id"])
    )

    assert access is None

    assert database_session.get(OutboxEvent, captured["event_id"]) is None

    # The previously committed account must remain intact.
    assert database_session.get(Account, account_id) is not None


@pytest.mark.parametrize(
    ("target_status", "event_type"),
    [
        (
            LearnerStatus.ARCHIVED,
            EventType.LEARNER_ARCHIVED,
        ),
        (
            LearnerStatus.ACTIVE,
            EventType.LEARNER_RESTORED,
        ),
    ],
)
def test_lifecycle_transition_persists_event(
    database_session,
    account,
    target_status,
    event_type,
):
    learner = create_test_learner(database_session, account)

    if target_status == LearnerStatus.ACTIVE:
        update_learner(
            database_session,
            account,
            learner.learner_id,
            LearnerUpdate(status=LearnerStatus.ARCHIVED),
        )

    learner_id = learner.learner_id

    update_learner(
        database_session,
        account,
        learner_id,
        LearnerUpdate(status=target_status),
    )

    database_session.expire_all()

    persisted = database_session.get(Learner, learner_id)

    assert persisted.status == target_status

    events = database_session.scalars(
        select(OutboxEvent).where(OutboxEvent.event_type == event_type.value)
    ).all()

    matching_events = [
        event for event in events if event.payload["data"]["learner_id"] == str(learner_id)
    ]

    assert len(matching_events) == 1
    assert matching_events[0].published_at is None


def test_lifecycle_event_failure_rolls_back_status(
    database_session,
    account,
):
    learner = create_test_learner(database_session, account)

    learner_id = learner.learner_id
    captured = {}

    def record_then_fail(session, event_type, data):
        event = record_event(session, event_type, data)

        captured["event_id"] = event.event_id

        session.flush()

        raise RuntimeError("Simulated lifecycle event failure")

    with (
        patch(
            "app.services.learner.record_event",
            side_effect=record_then_fail,
        ),
        pytest.raises(
            RuntimeError,
            match="Simulated lifecycle event failure",
        ),
    ):
        update_learner(
            database_session,
            account,
            learner_id,
            LearnerUpdate(status=LearnerStatus.ARCHIVED),
        )

    database_session.expire_all()

    persisted = database_session.get(Learner, learner_id)

    assert persisted.status == LearnerStatus.ACTIVE

    assert database_session.get(OutboxEvent, captured["event_id"]) is None
