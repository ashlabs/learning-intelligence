"""Learner creation and authorized retrieval operations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.schemas.events import EventType
from app.schemas.learner import LearnerUpdate
from app.services.outbox import record_event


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
        record_event(
            session,
            EventType.LEARNER_CREATED,
            {"learner_id": learner.learner_id},
        )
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


def update_learner(
    session: Session,
    account: Account,
    learner_id: UUID,
    request: LearnerUpdate,
) -> Learner:
    """Update an authorized learner profile or lifecycle status."""
    try:
        session.execute(
            select(Learner).where(Learner.learner_id == learner_id).with_for_update()
        ).scalar_one_or_none()

        learner = get_learner(session, account, learner_id)

        if learner is None:
            raise LookupError("Learner not found")

        values = request.model_dump(exclude_unset=True)

        if "status" in values:
            validate_lifecycle_permission(session, account, learner_id)

        previous_status = learner.status
        target_status = values.get("status", learner.status)

        profile_fields = set(values) - {"status"}

        if (
            learner.status == LearnerStatus.ARCHIVED
            and target_status != LearnerStatus.ACTIVE
            and profile_fields
        ):
            raise ValueError("Learner is not active")

        for field, value in values.items():
            setattr(learner, field, value)

        # Record an event only for an actual lifecycle transition.
        if previous_status != learner.status:
            event_type = (
                EventType.LEARNER_ARCHIVED
                if learner.status == LearnerStatus.ARCHIVED
                else EventType.LEARNER_RESTORED
            )

            record_event(
                session,
                event_type,
                {"learner_id": learner.learner_id},
            )

        session.commit()
        return learner

    except Exception:
        session.rollback()
        raise


def validate_lifecycle_permission(
    session: Session,
    account: Account,
    learner_id: UUID,
) -> None:
    """Authorize learner archival and restoration."""
    relationships = session.scalars(
        select(LearnerAccess).where(LearnerAccess.learner_id == learner_id)
    ).all()

    if any(
        access.account_id == account.account_id
        and access.role == LearnerRole.PARENT
        and access.status == LearnerAccessStatus.ACTIVE
        for access in relationships
    ):
        return

    has_parent = any(access.role == LearnerRole.PARENT for access in relationships)

    has_student_access = any(
        access.account_id == account.account_id
        and access.role == LearnerRole.STUDENT
        and access.status == LearnerAccessStatus.ACTIVE
        for access in relationships
    )

    if has_student_access and not has_parent:
        return

    raise PermissionError("Learner lifecycle operation is not permitted")
