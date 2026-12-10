"""Learner creation and authorized retrieval operations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, AccountStatus
from app.models.learner import Learner
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)


def create_learner(
    session: Session,
    account: Account,
    display_name: str,
    timezone: str,
    preferred_language: str,
    role: LearnerRole,
) -> Learner:
    """Create a learner and grant initial access atomically."""
    if account.status != AccountStatus.ACTIVE:
        raise PermissionError("Account is not active")

    learner = Learner(
        display_name=display_name,
        timezone=timezone,
        preferred_language=preferred_language,
    )

    try:
        session.add(learner)
        session.flush()

        access = LearnerAccess(
            account_id=account.account_id,
            learner_id=learner.learner_id,
            role=role,
        )

        session.add(access)
        session.commit()

        return learner

    except Exception:
        session.rollback()
        raise


def list_learners(
    session: Session,
    account: Account,
) -> list[Learner]:
    """List learners accessible to an active account."""
    if account.status != AccountStatus.ACTIVE:
        raise PermissionError("Account is not active")

    statement = (
        select(Learner)
        .join(LearnerAccess)
        .where(
            LearnerAccess.account_id == account.account_id,
            LearnerAccess.status == LearnerAccessStatus.ACTIVE,
        )
        .distinct()
        .order_by(Learner.created_at, Learner.learner_id)
    )

    return list(session.scalars(statement).all())


def get_learner(
    session: Session,
    account: Account,
    learner_id: UUID,
) -> Learner | None:
    """Retrieve a learner authorized for the account."""
    if account.status != AccountStatus.ACTIVE:
        raise PermissionError("Account is not active")

    statement = (
        select(Learner)
        .join(LearnerAccess)
        .where(
            Learner.learner_id == learner_id,
            LearnerAccess.account_id == account.account_id,
            LearnerAccess.status == LearnerAccessStatus.ACTIVE,
        )
        .distinct()
    )

    return session.scalar(statement)
