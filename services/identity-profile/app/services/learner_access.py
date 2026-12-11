"""Learner access retrieval and authorization."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.services.learner import get_learner


def list_learner_access(
    session: Session,
    account: Account,
    learner_id: UUID,
) -> list[LearnerAccess]:
    """Retrieve relationships visible to an authorized account."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        raise LookupError("Learner not found")

    parent_access = session.scalar(
        select(LearnerAccess).where(
            LearnerAccess.learner_id == learner_id,
            LearnerAccess.account_id == account.account_id,
            LearnerAccess.role == LearnerRole.PARENT,
            LearnerAccess.status == LearnerAccessStatus.ACTIVE,
        )
    )

    statement = select(LearnerAccess).where(LearnerAccess.learner_id == learner_id)

    if parent_access is None:
        statement = statement.where(LearnerAccess.account_id == account.account_id)

    statement = statement.order_by(
        LearnerAccess.created_at,
        LearnerAccess.learner_access_id,
    )

    return list(session.scalars(statement).all())
