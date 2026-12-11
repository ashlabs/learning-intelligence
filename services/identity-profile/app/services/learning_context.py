"""Learning context creation and authorized retrieval operations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.learner import Learner, LearnerStatus
from app.models.learning_context import LearningContext, LearningContextStatus, LearningContextType
from app.schemas.learning_context import LearningContextUpdate
from app.services.learner import get_learner


def create_learning_context(
    session: Session,
    account: Account,
    learner_id: UUID,
    display_name: str,
    context_type: LearningContextType,
    provider_name: str | None = None,
    description: str | None = None,
) -> LearningContext:
    """Create a learning context for an authorized active learner."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        raise LookupError("Learner not found")

    if learner.status != LearnerStatus.ACTIVE:
        raise ValueError("Learner is not active")

    context = LearningContext(
        learner_id=learner_id,
        display_name=display_name,
        provider_name=provider_name,
        context_type=context_type,
        description=description,
    )

    try:
        session.add(context)
        session.commit()
        return context

    except Exception:
        session.rollback()
        raise


def list_learning_contexts(
    session: Session,
    account: Account,
    learner_id: UUID,
) -> list[LearningContext]:
    """List learning contexts belonging to an authorized learner."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        raise LookupError("Learner not found")

    statement = (
        select(LearningContext)
        .where(LearningContext.learner_id == learner_id)
        .order_by(
            LearningContext.created_at,
            LearningContext.context_id,
        )
    )

    return list(session.scalars(statement).all())


def get_learning_context(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID,
) -> LearningContext | None:
    """Retrieve a context belonging to an authorized learner."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        return None

    statement = select(LearningContext).where(
        LearningContext.learner_id == learner_id,
        LearningContext.context_id == context_id,
    )

    return session.scalar(statement)


def update_learning_context(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID,
    request: LearningContextUpdate,
) -> LearningContext:
    """Update an authorized context profile or lifecycle status."""
    try:
        session.execute(
            select(Learner).where(Learner.learner_id == learner_id).with_for_update()
        ).scalar_one_or_none()

        learner = get_learner(session, account, learner_id)

        if learner is None:
            raise LookupError("Learner not found")

        if learner.status != LearnerStatus.ACTIVE:
            raise ValueError("Learner is not active")

        context = get_learning_context(session, account, learner_id, context_id)

        if context is None:
            raise LookupError("Learning context not found")

        values = request.model_dump(exclude_unset=True)

        target_status = values.get("status", context.status)

        profile_fields = set(values) - {"status"}

        if (
            context.status == LearningContextStatus.ARCHIVED
            and target_status != LearningContextStatus.ACTIVE
            and profile_fields
        ):
            raise ValueError("Learning context is not active")

        for field, value in values.items():
            setattr(context, field, value)

        session.commit()
        return context

    except Exception:
        session.rollback()
        raise
