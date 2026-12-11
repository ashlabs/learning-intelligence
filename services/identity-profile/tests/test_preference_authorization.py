"""Tests for learning preference authorization policies."""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.services.learning_preferences import (
    validate_write_permission,
)

LEARNER_ID = uuid4()
PARENT_ID = uuid4()
STUDENT_ID = uuid4()
UNRELATED_ID = uuid4()


def create_account(account_id):
    """Construct an active account."""
    return Account(
        account_id=account_id,
        status=AccountStatus.ACTIVE,
    )


def create_access(
    account_id,
    role,
    status=LearnerAccessStatus.ACTIVE,
):
    """Construct a learner access relationship."""
    return LearnerAccess(
        account_id=account_id,
        learner_id=LEARNER_ID,
        role=role,
        status=status,
    )


def create_session(*relationships):
    """Provide a session with synthetic access relationships."""
    session = MagicMock()
    session.scalars.return_value.all.return_value = list(relationships)
    return session


def test_parent_can_modify_preferences():
    session = create_session(create_access(PARENT_ID, LearnerRole.PARENT))

    validate_write_permission(
        session,
        create_account(PARENT_ID),
        LEARNER_ID,
    )


def test_independent_student_can_modify_preferences():
    session = create_session(create_access(STUDENT_ID, LearnerRole.STUDENT))

    validate_write_permission(
        session,
        create_account(STUDENT_ID),
        LEARNER_ID,
    )


def test_parent_managed_student_cannot_modify_preferences():
    session = create_session(
        create_access(PARENT_ID, LearnerRole.PARENT),
        create_access(STUDENT_ID, LearnerRole.STUDENT),
    )

    with pytest.raises(PermissionError):
        validate_write_permission(
            session,
            create_account(STUDENT_ID),
            LEARNER_ID,
        )


def test_unrelated_account_cannot_modify_preferences():
    session = create_session(create_access(STUDENT_ID, LearnerRole.STUDENT))

    with pytest.raises(PermissionError):
        validate_write_permission(
            session,
            create_account(UNRELATED_ID),
            LEARNER_ID,
        )


@pytest.mark.parametrize("role", [LearnerRole.PARENT, LearnerRole.STUDENT])
def test_revoked_access_cannot_modify_preferences(role):
    session = create_session(
        create_access(
            STUDENT_ID,
            role,
            LearnerAccessStatus.REVOKED,
        )
    )

    with pytest.raises(PermissionError):
        validate_write_permission(
            session,
            create_account(STUDENT_ID),
            LEARNER_ID,
        )


def test_account_with_both_roles_can_modify_preferences():
    session = create_session(
        create_access(PARENT_ID, LearnerRole.PARENT),
        create_access(PARENT_ID, LearnerRole.STUDENT),
    )

    validate_write_permission(
        session,
        create_account(PARENT_ID),
        LEARNER_ID,
    )


def test_account_without_relationship_cannot_modify_preferences():
    session = create_session()

    with pytest.raises(PermissionError):
        validate_write_permission(
            session,
            create_account(STUDENT_ID),
            LEARNER_ID,
        )
