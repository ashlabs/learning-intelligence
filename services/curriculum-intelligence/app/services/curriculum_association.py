"""Authorized curriculum association operations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.identity_profile import VerifiedLearnerContext
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_association import (
    CurriculumAssociation,
    CurriculumAssociationStatus,
)
from app.schemas.curriculum_association import (
    AssociatedPublishedCurriculumResponse,
    CurriculumAssociationCreate,
    CurriculumAssociationResponse,
)
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumStateError,
    get_curriculum,
)
from app.services.curriculum_publication import get_published_curriculum


class CurriculumAssociationNotFoundError(Exception):
    """Association does not exist within the authorized context."""


def create_association(
    session: Session,
    account_id: UUID,
    context: VerifiedLearnerContext,
    request: CurriculumAssociationCreate,
) -> CurriculumAssociation:
    """Associate an owned, approved curriculum with an active context."""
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
) -> CurriculumAssociation:
    """Retrieve an association belonging to the authorized context."""
    association = session.scalar(
        select(CurriculumAssociation).where(
            CurriculumAssociation.curriculum_association_id == association_id,
            CurriculumAssociation.learning_context_id == context.context_id,
        )
    )

    if association is None:
        raise CurriculumAssociationNotFoundError("Curriculum association not found")

    return association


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
