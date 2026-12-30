"""Administrator-managed learner-level parent relationships for school demos."""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import LearnerAccess, LearnerAccessStatus, LearnerRole
from app.models.learning_context import LearningContext
from app.models.school import SchoolRole
from app.models.school_class import ClassEnrollment, SchoolClass
from app.services.school import require_school_membership
from app.services.school_management import require_active_account

logger = logging.getLogger(__name__)


def require_parent_management_scope(
    session: Session, account: Account, school_id: UUID, learner_id: UUID,
    *, for_update: bool = False,
) -> None:
    """Authorize management without granting the administrator personal learning access."""
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    statement = (
        select(Learner)
        .join(ClassEnrollment, ClassEnrollment.learner_id == Learner.learner_id)
        .join(SchoolClass, SchoolClass.class_id == ClassEnrollment.class_id)
        .where(
            Learner.learner_id == learner_id,
            Learner.status == LearnerStatus.ACTIVE,
            SchoolClass.school_id == school_id,
            SchoolClass.is_active.is_(True),
        )
    )
    if for_update:
        # Serialize link changes and hold the current enrollment until commit.
        statement = statement.with_for_update(of=(Learner, ClassEnrollment))
    if session.scalar(statement) is None:
        raise LookupError("Learner is not on this school's active roster")

    # Parent links authorize the child's learner-level profile, not just one
    # context. Refuse to let a single school alter cross-institution access.
    foreign_enrollment = session.scalar(
        select(ClassEnrollment.class_id)
        .join(SchoolClass, SchoolClass.class_id == ClassEnrollment.class_id)
        .where(ClassEnrollment.learner_id == learner_id, SchoolClass.school_id != school_id)
        .limit(1)
    )
    foreign_context = session.scalar(
        select(LearningContext.context_id)
        .join(SchoolClass, SchoolClass.class_id == LearningContext.school_class_id)
        .where(LearningContext.learner_id == learner_id, SchoolClass.school_id != school_id)
        .limit(1)
    )
    if foreign_enrollment is not None or foreign_context is not None:
        raise LookupError("Parent access cannot be managed for this learner through this school")


def parent_relationships(learner_id: UUID):
    return select(LearnerAccess).where(
        LearnerAccess.learner_id == learner_id,
        LearnerAccess.role == LearnerRole.PARENT,
    )


def list_school_parent_access(
    session: Session, account: Account, school_id: UUID, learner_id: UUID,
) -> list[LearnerAccess]:
    require_parent_management_scope(session, account, school_id, learner_id)
    return list(session.scalars(
        parent_relationships(learner_id).order_by(
            LearnerAccess.created_at, LearnerAccess.learner_access_id,
        )
    ).all())


def grant_school_parent_access(
    session: Session, account: Account, school_id: UUID, learner_id: UUID,
    parent_account_id: UUID,
) -> LearnerAccess:
    """Create or reactivate a parent relationship, preserving other roles."""
    try:
        require_parent_management_scope(session, account, school_id, learner_id, for_update=True)
        if parent_account_id == account.account_id:
            raise LookupError("A different administrator must approve parent access for your account")
        require_active_account(session, parent_account_id)
        actor_id = account.account_id
        access = session.scalar(parent_relationships(learner_id).where(
            LearnerAccess.account_id == parent_account_id,
        ))
        changed = access is None or access.status != LearnerAccessStatus.ACTIVE
        if access is None:
            access = LearnerAccess(
                account_id=parent_account_id, learner_id=learner_id,
                role=LearnerRole.PARENT, status=LearnerAccessStatus.ACTIVE,
            )
            session.add(access)
        else:
            access.status = LearnerAccessStatus.ACTIVE
        session.commit()
        if changed:
            logger.info(
                "parent_access_granted school_id=%s learner_id=%s actor_id=%s parent_account_id=%s",
                school_id, learner_id, actor_id, parent_account_id,
            )
        return access
    except Exception:
        session.rollback()
        raise


def revoke_school_parent_access(
    session: Session, account: Account, school_id: UUID, learner_id: UUID,
    parent_account_id: UUID,
) -> None:
    """Revoke only the parent role; keep the relationship and all learning data."""
    try:
        require_parent_management_scope(session, account, school_id, learner_id, for_update=True)
        actor_id = account.account_id
        access = session.scalar(parent_relationships(learner_id).where(
            LearnerAccess.account_id == parent_account_id,
        ))
        changed = access is not None and access.status == LearnerAccessStatus.ACTIVE
        if changed:
            access.status = LearnerAccessStatus.REVOKED
        session.commit()
        if changed:
            logger.info(
                "parent_access_revoked school_id=%s learner_id=%s actor_id=%s parent_account_id=%s",
                school_id, learner_id, actor_id, parent_account_id,
            )
    except Exception:
        session.rollback()
        raise
