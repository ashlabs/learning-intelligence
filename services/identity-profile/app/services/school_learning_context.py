"""Class-scoped learning contexts without granting personal learner access."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.learner import Learner, LearnerStatus
from app.models.learning_context import LearningContext, LearningContextType
from app.models.school import School, SchoolRole
from app.models.school_class import ClassEnrollment
from app.services.school import get_scoped_class, require_school_membership


def resolve_class_context(
    session: Session,
    account: Account,
    school_id: UUID,
    class_id: UUID,
    learner_id: UUID,
    role: SchoolRole,
    *,
    create: bool = False,
) -> LearningContext | None:
    """Verify the current school role, class assignment and active enrollment."""
    membership = require_school_membership(session, account, school_id, role)
    school_class = get_scoped_class(session, membership, class_id)
    learner = session.scalar(
        select(Learner)
        .join(ClassEnrollment, ClassEnrollment.learner_id == Learner.learner_id)
        .where(
            Learner.learner_id == learner_id,
            Learner.status == LearnerStatus.ACTIVE,
            ClassEnrollment.class_id == school_class.class_id,
        )
    )
    if learner is None:
        raise LookupError("Learner is not enrolled in this class")

    statement = select(LearningContext).where(
        LearningContext.school_class_id == class_id,
        LearningContext.learner_id == learner_id,
    )
    context = session.scalar(statement)
    if context is not None or not create:
        return context

    school = session.get(School, school_id)
    context = LearningContext(
        learner_id=learner_id,
        school_class_id=class_id,
        display_name=school_class.display_name,
        provider_name=school.display_name,
        context_type=LearningContextType.SCHOOL,
    )
    try:
        session.add(context)
        session.commit()
        return context
    except IntegrityError:
        session.rollback()
        # A concurrent request can create the same learner/class context.
        existing = session.scalar(statement)
        if existing is not None:
            return existing
        raise
    except Exception:
        session.rollback()
        raise
