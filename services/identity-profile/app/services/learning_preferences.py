"""Learning preference persistence and authorization."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import (
    LearnerAccess,
    LearnerAccessStatus,
    LearnerRole,
)
from app.models.learning_context import LearningContextStatus
from app.models.learning_preferences import LearningPreferences
from app.schemas.events import EventType
from app.schemas.learning_preferences import (
    AvailabilityWindow,
    LearningPreferencesWrite,
)
from app.services.learner import get_learner
from app.services.learning_context import get_learning_context
from app.services.outbox import record_event
from app.services.preference_resolution import (
    PREFERENCE_FIELDS,
    resolve_preferences,
)


def validate_scope(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID | None = None,
    *,
    write: bool = False,
) -> None:
    """Validate learner access and preference scope."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        raise LookupError("Learner not found")

    if write:
        if learner.status != LearnerStatus.ACTIVE:
            raise ValueError("Learner is not active")

        validate_write_permission(session, account, learner_id)

    if context_id is not None:
        context = get_learning_context(session, account, learner_id, context_id)

        if context is None:
            raise LookupError("Learning context not found")

        if write and context.status != LearningContextStatus.ACTIVE:
            raise ValueError("Learning context is not active")


def validate_write_permission(
    session: Session,
    account: Account,
    learner_id: UUID,
) -> None:
    """Protect preferences managed through parent relationships."""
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

    if any(access.role == LearnerRole.PARENT for access in relationships):
        raise PermissionError("Parent-managed preferences require parent authorization")

    if not any(
        access.account_id == account.account_id
        and access.role == LearnerRole.STUDENT
        and access.status == LearnerAccessStatus.ACTIVE
        for access in relationships
    ):
        raise PermissionError("Preference access denied")


def get_scope_preferences(
    session: Session,
    learner_id: UUID,
    context_id: UUID | None = None,
) -> LearningPreferences | None:
    """Retrieve a stored learner or context preference record."""
    statement = select(LearningPreferences).where(
        LearningPreferences.learner_id == learner_id,
        LearningPreferences.context_id == context_id,
        LearningPreferences.curriculum_association_id.is_(None),
    )

    return session.scalar(statement)


def to_preference_values(
    preferences: LearningPreferences | None,
) -> LearningPreferencesWrite | None:
    """Convert persisted preferences into validated values."""
    if preferences is None:
        return None

    return LearningPreferencesWrite.model_validate(
        {field: getattr(preferences, field) for field in PREFERENCE_FIELDS}
    )


def validate_availability_override(
    inherited: list[AvailabilityWindow] | None,
    override: list[AvailabilityWindow] | None,
) -> None:
    """Prevent overrides from expanding inherited availability."""
    if inherited is None or override is None:
        return

    for window in override:
        covered_until = window.start_time

        for allowed in inherited:
            if allowed.day_of_week != window.day_of_week:
                continue

            if allowed.start_time <= covered_until and allowed.end_time > covered_until:
                covered_until = allowed.end_time

            if covered_until >= window.end_time:
                break

        if covered_until < window.end_time:
            raise ValueError("Availability exceeds inherited availability")


def get_preferences(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID | None = None,
) -> LearningPreferences | None:
    """Retrieve explicit preferences for an authorized scope."""
    validate_scope(session, account, learner_id, context_id)

    return get_scope_preferences(session, learner_id, context_id)


def get_resolved_preferences(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID | None = None,
) -> dict:
    """Resolve effective preferences for an authorized scope."""
    validate_scope(session, account, learner_id, context_id)

    learner_preferences = get_scope_preferences(session, learner_id)

    context_preferences = (
        get_scope_preferences(session, learner_id, context_id) if context_id is not None else None
    )

    return resolve_preferences(
        learner=to_preference_values(learner_preferences),
        context=to_preference_values(context_preferences),
    )


def replace_preferences(
    session: Session,
    account: Account,
    learner_id: UUID,
    request: LearningPreferencesWrite,
    context_id: UUID | None = None,
) -> LearningPreferences:
    """Create or replace preferences for an authorized scope."""
    try:
        session.execute(
            select(Learner).where(Learner.learner_id == learner_id).with_for_update()
        ).scalar_one_or_none()

        validate_scope(
            session,
            account,
            learner_id,
            context_id,
            write=True,
        )

        if context_id is not None:
            inherited = to_preference_values(get_scope_preferences(session, learner_id))

            if inherited is not None:
                validate_availability_override(
                    inherited.available_time_windows,
                    request.available_time_windows,
                )

        preferences = get_scope_preferences(session, learner_id, context_id)
        previous_values = to_preference_values(preferences)

        if preferences is None:
            preferences = LearningPreferences(
                learner_id=learner_id,
                context_id=context_id,
            )
            session.add(preferences)

        values = request.model_dump()
        values["available_time_windows"] = request.model_dump(mode="json")["available_time_windows"]

        for field, value in values.items():
            setattr(preferences, field, value)

        if previous_values != request:
            record_event(
                session,
                EventType.LEARNING_PREFERENCES_UPDATED,
                {
                    "learner_id": learner_id,
                    "context_id": context_id,
                },
            )

        session.commit()
        return preferences

    except Exception:
        session.rollback()
        raise


def patch_preferences(
    session: Session,
    account: Account,
    learner_id: UUID,
    request: LearningPreferencesWrite,
    context_id: UUID | None = None,
) -> LearningPreferences:
    """Update selected preferences while preserving other values."""
    try:
        session.execute(
            select(Learner).where(Learner.learner_id == learner_id).with_for_update()
        ).scalar_one_or_none()

        validate_scope(
            session,
            account,
            learner_id,
            context_id,
            write=True,
        )

        existing = to_preference_values(get_scope_preferences(session, learner_id, context_id))

        values = existing.model_dump() if existing is not None else {}

        values.update(request.model_dump(exclude_unset=True))

        merged = LearningPreferencesWrite.model_validate(values)

        return replace_preferences(
            session,
            account,
            learner_id,
            merged,
            context_id,
        )

    except Exception:
        session.rollback()
        raise


def delete_preferences(
    session: Session,
    account: Account,
    learner_id: UUID,
    context_id: UUID | None = None,
) -> None:
    """Remove explicit preferences from an authorized scope."""
    try:
        session.execute(
            select(Learner).where(Learner.learner_id == learner_id).with_for_update()
        ).scalar_one_or_none()

        validate_scope(
            session,
            account,
            learner_id,
            context_id,
            write=True,
        )

        preferences = get_scope_preferences(session, learner_id, context_id)

        if preferences is not None:
            session.delete(preferences)

            record_event(
                session,
                EventType.LEARNING_PREFERENCES_UPDATED,
                {
                    "learner_id": learner_id,
                    "context_id": context_id,
                },
            )

        session.commit()

    except Exception:
        session.rollback()
        raise
