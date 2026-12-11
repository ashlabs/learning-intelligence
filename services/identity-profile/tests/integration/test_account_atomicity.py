"""PostgreSQL-backed tests for account deactivation atomicity."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.account import Account, AccountStatus
from app.models.learner import Learner
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.models.outbox_event import OutboxEvent
from app.schemas.events import EventType
from app.services.account import deactivate_account
from app.services.learner import create_learner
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
def learners(database_session, account):
    """Create multiple learners associated with the account."""
    return [
        create_learner(
            session=database_session,
            account=account,
            display_name=f"Integration Test Learner {index}",
            timezone="America/Los_Angeles",
            preferred_language="en",
            role=LearnerRole.PARENT,
        )
        for index in range(3)
    ]


def get_access_relationships(session, account_id):
    """Retrieve access relationships for the test account."""
    return session.scalars(
        select(LearnerAccess).where(LearnerAccess.account_id == account_id)
    ).all()


def get_revocation_events(session, account_id):
    """Retrieve access revocation events for the account."""
    events = session.scalars(
        select(OutboxEvent).where(OutboxEvent.event_type == EventType.LEARNER_ACCESS_REVOKED.value)
    ).all()

    return [event for event in events if event.payload["data"]["account_id"] == str(account_id)]


def test_deactivation_persists_revocations_and_events(database_session, account, learners):
    account_id = account.account_id
    learner_ids = {learner.learner_id for learner in learners}

    deactivate_account(database_session, account)

    database_session.expire_all()

    persisted_account = database_session.get(Account, account_id)

    assert persisted_account.status == AccountStatus.DEACTIVATED

    relationships = get_access_relationships(database_session, account_id)

    assert len(relationships) == 3

    assert all(relationship.status == LearnerAccessStatus.REVOKED for relationship in relationships)

    events = get_revocation_events(database_session, account_id)

    assert len(events) == 3

    assert {event.payload["data"]["learner_access_id"] for event in events} == {
        str(relationship.learner_access_id) for relationship in relationships
    }

    assert {event.payload["data"]["learner_id"] for event in events} == {
        str(learner_id) for learner_id in learner_ids
    }

    assert all(event.published_at is None for event in events)

    # Deactivation must preserve learner records.
    for learner_id in learner_ids:
        assert database_session.get(Learner, learner_id) is not None


def test_event_failure_rolls_back_deactivation(database_session, account, learners):
    account_id = account.account_id
    captured_event_ids = []

    def record_then_fail(session, event_type, data):
        event = record_event(session, event_type, data)

        captured_event_ids.append(event.event_id)

        session.flush()

        if len(captured_event_ids) == 2:
            raise RuntimeError("Simulated access revocation event failure")

        return event

    with (
        patch(
            "app.services.account.record_event",
            side_effect=record_then_fail,
        ),
        pytest.raises(
            RuntimeError,
            match="Simulated access revocation event failure",
        ),
    ):
        deactivate_account(database_session, account)

    database_session.expire_all()

    persisted_account = database_session.get(Account, account_id)

    assert persisted_account.status == AccountStatus.ACTIVE

    relationships = get_access_relationships(database_session, account_id)

    assert len(relationships) == len(learners)

    assert all(relationship.status == LearnerAccessStatus.ACTIVE for relationship in relationships)

    assert len(captured_event_ids) == 2

    for event_id in captured_event_ids:
        assert database_session.get(OutboxEvent, event_id) is None

    assert get_revocation_events(database_session, account_id) == []
