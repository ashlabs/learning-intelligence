"""Authorized curriculum association operations."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.identity_profile import VerifiedLearnerContext
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_association import (
    CurriculumAssociation,
    CurriculumAssociationStatus,
)
from app.models.unit import Unit
from app.schemas.curriculum_association import (
    AssociatedPublishedCurriculumResponse,
    CurriculumAssociationCreate,
    CurriculumAssociationResponse,
    CurriculumMilestoneUpdate,
    UnitMilestone,
)
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumStateError,
    get_curriculum,
)
from app.services.curriculum_publication import get_published_curriculum


class CurriculumAssociationNotFoundError(Exception):
    """Association does not exist within the authorized context."""


class CurriculumMilestoneValidationError(ValueError):
    """Milestones do not match the assigned published curriculum or dates."""


def validate_unit_milestones(
    session: Session,
    curriculum_id: UUID,
    milestones: list[UnitMilestone],
    start_date: date | None,
    end_date: date | None,
) -> list[dict]:
    if not milestones:
        return []

    valid_units = set(
        session.scalars(select(Unit.unit_id).where(Unit.curriculum_id == curriculum_id)).all()
    )
    for milestone in milestones:
        if milestone.unit_id not in valid_units:
            raise CurriculumMilestoneValidationError(
                "Milestone unit does not belong to the assigned curriculum"
            )
        if start_date is not None and milestone.target_date < start_date:
            raise CurriculumMilestoneValidationError("Milestone is before the assignment start date")
        if end_date is not None and milestone.target_date > end_date:
            raise CurriculumMilestoneValidationError("Milestone is after the assignment target date")

    return [milestone.model_dump(mode="json") for milestone in milestones]


def create_association(
    session: Session,
    account_id: UUID,
    context: VerifiedLearnerContext,
    request: CurriculumAssociationCreate,
) -> CurriculumAssociation:
    """Associate an owned, approved curriculum with an active context."""
    if context.school_class_id is not None and not context.can_manage_school_assignment:
        raise PermissionError("School curriculum assignments require an authorized educator")

    if request.unit_milestones and (
        context.school_class_id is None or not context.can_manage_school_assignment
    ):
        raise PermissionError("Unit milestones require an authorized school educator")

    if context.learner_status != "active" or context.context_status != "active":
        raise CurriculumStateError("Learner and learning context must be active")

    try:
        curriculum = get_curriculum(session, account_id, request.curriculum_id, lock=True)

        if curriculum.status != CurriculumStatus.APPROVED:
            raise CurriculumStateError("Curriculum must be approved")

        existing = session.scalar(
            select(CurriculumAssociation).where(
                CurriculumAssociation.learning_context_id == context.context_id,
                CurriculumAssociation.curriculum_id == request.curriculum_id,
                CurriculumAssociation.status == CurriculumAssociationStatus.ACTIVE,
            )
        )

        if existing is not None:
            raise CurriculumStateError("An active curriculum association already exists")

        association = CurriculumAssociation(
            curriculum_id=request.curriculum_id,
            learning_context_id=context.context_id,
            associated_by_account_id=account_id,
            start_date=request.start_date,
            end_date=request.end_date,
            unit_milestones=validate_unit_milestones(
                session,
                request.curriculum_id,
                request.unit_milestones,
                request.start_date,
                request.end_date,
            ),
        )

        session.add(association)
        session.commit()
        session.refresh(association)

        return association

    except Exception:
        session.rollback()
        raise


def list_associations(
    session: Session,
    context: VerifiedLearnerContext,
) -> list[CurriculumAssociation]:
    """Retrieve associations for the authorized context."""
    return list(
        session.scalars(
            select(CurriculumAssociation)
            .where(CurriculumAssociation.learning_context_id == context.context_id)
            .order_by(
                CurriculumAssociation.created_at,
                CurriculumAssociation.curriculum_association_id,
            )
        ).all()
    )


def get_association(
    session: Session,
    context: VerifiedLearnerContext,
    association_id: UUID,
    *,
    lock: bool = False,
) -> CurriculumAssociation:
    """Retrieve an association belonging to the authorized context."""
    statement = select(CurriculumAssociation).where(
        CurriculumAssociation.curriculum_association_id == association_id,
        CurriculumAssociation.learning_context_id == context.context_id,
    )
    if lock:
        statement = statement.with_for_update()

    association = session.scalar(statement)

    if association is None:
        raise CurriculumAssociationNotFoundError("Curriculum association not found")

    return association


def update_unit_milestones(
    session: Session,
    context: VerifiedLearnerContext,
    association_id: UUID,
    request: CurriculumMilestoneUpdate,
) -> CurriculumAssociation:
    """Update an active school assignment without changing curriculum or evidence."""
    if context.school_class_id is None or not context.can_manage_school_assignment:
        raise PermissionError("Unit milestones require an authorized school educator")
    if context.learner_status != "active" or context.context_status != "active":
        raise CurriculumStateError("Learner and learning context must be active")

    try:
        association = get_association(session, context, association_id, lock=True)
        if association.status != CurriculumAssociationStatus.ACTIVE:
            raise CurriculumStateError("Only active assignments can have their milestones updated")
        association.unit_milestones = validate_unit_milestones(
            session,
            association.curriculum_id,
            request.unit_milestones,
            association.start_date,
            association.end_date,
        )
        session.commit()
        session.refresh(association)
        return association
    except Exception:
        session.rollback()
        raise


def get_associated_published_curriculum(
    session: Session,
    context: VerifiedLearnerContext,
    association_id: UUID,
) -> AssociatedPublishedCurriculumResponse:
    """Retrieve published content through an authorized association."""
    association = get_association(session, context, association_id)

    curriculum = session.get(Curriculum, association.curriculum_id)

    if curriculum is None:
        raise CurriculumNotFoundError("Curriculum not found")

    published = get_published_curriculum(
        session,
        curriculum.created_by_account_id,
        curriculum.curriculum_id,
    )

    return AssociatedPublishedCurriculumResponse(
        learner_id=context.learner_id,
        association=CurriculumAssociationResponse.model_validate(association),
        published=published,
    )
