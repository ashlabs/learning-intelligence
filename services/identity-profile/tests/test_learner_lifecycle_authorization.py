"""Tests for learner lifecycle authorization."""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.account import Account, AccountStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.services.learner import validate_lifecycle_permission

LEARNER_ID = uuid4()
PARENT_ID = uuid4()
STUDENT_ID = uuid4()
UNRELATED_ID = uuid4()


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


def validate_permission(account_id, *relationships):
    """Evaluate lifecycle authorization using synthetic relationships."""
    session = MagicMock()
    session.scalars.return_value.all.return_value = list(relationships)

    account = Account(
        account_id=account_id,
        status=AccountStatus.ACTIVE,
    )

    validate_lifecycle_permission(session, account, LEARNER_ID)


def test_parent_lifecycle_permission():
    validate_permission(
        PARENT_ID,
        create_access(PARENT_ID, LearnerRole.PARENT),
    )


def test_independent_student_lifecycle_permission():
    validate_permission(
        STUDENT_ID,
        create_access(STUDENT_ID, LearnerRole.STUDENT),
    )


@pytest.mark.parametrize(
    "parent_status",
    [
        LearnerAccessStatus.ACTIVE,
        LearnerAccessStatus.REVOKED,
    ],
)
def test_parent_managed_student_denied(parent_status):
    with pytest.raises(PermissionError):
        validate_permission(
            STUDENT_ID,
            create_access(
                PARENT_ID,
                LearnerRole.PARENT,
                parent_status,
            ),
            create_access(
                STUDENT_ID,
                LearnerRole.STUDENT,
            ),
        )


@pytest.mark.parametrize(
    "role",
    [LearnerRole.PARENT, LearnerRole.STUDENT],
)
def test_revoked_relationship_denied(role):
    with pytest.raises(PermissionError):
        validate_permission(
            STUDENT_ID,
            create_access(
                STUDENT_ID,
                role,
                LearnerAccessStatus.REVOKED,
            ),
        )


def test_unrelated_account_denied():
    with pytest.raises(PermissionError):
        validate_permission(
            UNRELATED_ID,
            create_access(PARENT_ID, LearnerRole.PARENT),
        )


def test_account_without_relationship_denied():
    with pytest.raises(PermissionError):
        validate_permission(STUDENT_ID)


def test_account_with_both_roles_allowed():
    validate_permission(
        PARENT_ID,
        create_access(PARENT_ID, LearnerRole.PARENT),
        create_access(PARENT_ID, LearnerRole.STUDENT),
    )
