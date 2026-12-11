"""Tests for transactional account deactivation events."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.schemas.events import EventType
from app.services.account import deactivate_account

ACCOUNT_ID = uuid4()
SERVICE = "app.services.account"


@pytest.fixture
def account():
    """Construct an active account."""
    return Account(
        account_id=ACCOUNT_ID,
        status=AccountStatus.ACTIVE,
    )


def create_relationship():
    """Construct a revoked relationship result."""
    return SimpleNamespace(
        learner_access_id=uuid4(),
        learner_id=uuid4(),
        account_id=ACCOUNT_ID,
    )


@pytest.mark.parametrize("relationship_count", [1, 3, 5])
def test_revocation_events(account, relationship_count):
    session = MagicMock()
    session.scalar.return_value = account

    relationships = [create_relationship() for _ in range(relationship_count)]

    session.execute.return_value.all.return_value = relationships

    with patch(f"{SERVICE}.record_event") as event:
        deactivate_account(session, account)

    assert account.status == AccountStatus.DEACTIVATED
    assert event.call_count == relationship_count

    for relationship in relationships:
        event.assert_any_call(
            session,
            EventType.LEARNER_ACCESS_REVOKED,
            {
                "learner_access_id": (relationship.learner_access_id),
                "learner_id": relationship.learner_id,
                "account_id": relationship.account_id,
            },
        )

    session.commit.assert_called_once()
    session.rollback.assert_not_called()


def test_no_relationships_no_events(account):
    session = MagicMock()
    session.scalar.return_value = account
    session.execute.return_value.all.return_value = []

    with patch(f"{SERVICE}.record_event") as event:
        deactivate_account(session, account)

    assert account.status == AccountStatus.DEACTIVATED
    event.assert_not_called()
    session.commit.assert_called_once()


def test_repeated_deactivation_no_events(account):
    account.status = AccountStatus.DEACTIVATED

    session = MagicMock()
    session.scalar.return_value = account

    with patch(f"{SERVICE}.record_event") as event:
        deactivate_account(session, account)

    event.assert_not_called()
    session.execute.assert_not_called()


def test_missing_account_no_events(account):
    session = MagicMock()
    session.scalar.return_value = None

    with (
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(LookupError),
    ):
        deactivate_account(session, account)

    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_event_failure_prevents_deactivation_commit(account):
    session = MagicMock()
    session.scalar.return_value = account

    session.execute.return_value.all.return_value = [
        create_relationship(),
        create_relationship(),
    ]

    with (
        patch(
            f"{SERVICE}.record_event",
            side_effect=[
                None,
                RuntimeError("Event creation failed"),
            ],
        ) as event,
        pytest.raises(RuntimeError),
    ):
        deactivate_account(session, account)

    assert event.call_count == 2
    session.commit.assert_not_called()
    session.rollback.assert_called_once()


def test_revocation_failure_no_events(account):
    session = MagicMock()
    session.scalar.return_value = account
    session.execute.side_effect = RuntimeError("Access revocation failed")

    with (
        patch(f"{SERVICE}.record_event") as event,
        pytest.raises(RuntimeError),
    ):
        deactivate_account(session, account)

    event.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_called_once()
