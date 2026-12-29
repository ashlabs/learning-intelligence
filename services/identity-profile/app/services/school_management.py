"""Administrator-scoped student onboarding and school access management."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import LearnerAccess, LearnerRole
from app.models.school import SchoolMembership, SchoolRole
from app.models.school_class import ClassEnrollment, ClassTeacherAssignment, SchoolClass
from app.schemas.events import EventType
from app.schemas.school import SchoolLearnerCreate
from app.services.outbox import record_event
from app.services.school import get_scoped_class, require_school_membership


def require_active_account(session: Session, account_id: UUID) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.status != AccountStatus.ACTIVE:
        raise LookupError("Account is not initialized or active")
    return account


def administrator_class(
    session: Session, account: Account, school_id: UUID, class_id: UUID
) -> SchoolClass:
    admin = require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    return get_scoped_class(session, admin, class_id)


def school_roster_statement(school_id: UUID):
    """Only active learners explicitly enrolled in active classes of this school."""
    return (
        select(Learner)
        .join(ClassEnrollment, ClassEnrollment.learner_id == Learner.learner_id)
        .join(SchoolClass, SchoolClass.class_id == ClassEnrollment.class_id)
        .where(
            SchoolClass.school_id == school_id,
            SchoolClass.is_active.is_(True),
            Learner.status == LearnerStatus.ACTIVE,
        )
        .distinct()
    )


def list_school_learners(session: Session, account: Account, school_id: UUID) -> list[Learner]:
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    return list(
        session.scalars(
            school_roster_statement(school_id).order_by(Learner.display_name, Learner.learner_id)
        ).all()
    )


def create_enrolled_learner(
    session: Session,
    account: Account,
    school_id: UUID,
    class_id: UUID,
    request: SchoolLearnerCreate,
) -> Learner:
    """Create a new learner, personal grants, enrollment and outbox event atomically."""
    school_class = administrator_class(session, account, school_id, class_id)
    student = require_active_account(session, request.student_account_id)
    parent = (
        require_active_account(session, request.parent_account_id)
        if request.parent_account_id is not None
        else None
    )
    learner = Learner(
        display_name=request.display_name,
        timezone=request.timezone,
        preferred_language=request.preferred_language,
    )
    try:
        session.add(learner)
        session.flush()
        session.add(
            LearnerAccess(
                account_id=student.account_id, learner_id=learner.learner_id,
                role=LearnerRole.STUDENT,
            )
        )
        if parent is not None:
            session.add(
                LearnerAccess(
                    account_id=parent.account_id, learner_id=learner.learner_id,
                    role=LearnerRole.PARENT,
                )
            )
        session.add(ClassEnrollment(class_id=school_class.class_id, learner_id=learner.learner_id))
        record_event(session, EventType.LEARNER_CREATED, {"learner_id": learner.learner_id})
        session.commit()
        return learner
    except Exception:
        session.rollback()
        raise


def enroll_school_learner(
    session: Session, account: Account, school_id: UUID, class_id: UUID, learner_id: UUID
) -> None:
    """Enroll only a learner already on this institution's active roster."""
    school_class = administrator_class(session, account, school_id, class_id)
    learner = session.scalar(
        school_roster_statement(school_id).where(Learner.learner_id == learner_id)
    )
    if learner is None:
        raise LookupError("Learner is not on this school's roster")

    key = (school_class.class_id, learner.learner_id)
    if session.get(ClassEnrollment, key) is None:
        try:
            session.add(ClassEnrollment(class_id=key[0], learner_id=key[1]))
            session.commit()
        except Exception:
            session.rollback()
            raise


def remove_class_enrollment(
    session: Session, account: Account, school_id: UUID, class_id: UUID, learner_id: UUID
) -> None:
    """Remove the class relationship; preserve the learner and learning records."""
    school_class = administrator_class(session, account, school_id, class_id)
    enrollment = session.get(ClassEnrollment, (school_class.class_id, learner_id))
    if enrollment is not None:
        try:
            session.delete(enrollment)
            session.commit()
        except Exception:
            session.rollback()
            raise


def grant_school_teacher(
    session: Session, account: Account, school_id: UUID, teacher_account_id: UUID
) -> SchoolMembership:
    """Grant only an institution-local teacher role to an initialized account."""
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    teacher = require_active_account(session, teacher_account_id)
    try:
        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.account_id == teacher.account_id,
                SchoolMembership.role == SchoolRole.TEACHER,
            )
        )
        if membership is None:
            membership = SchoolMembership(
                school_id=school_id, account_id=teacher.account_id, role=SchoolRole.TEACHER
            )
            session.add(membership)
        elif not membership.is_active:
            # Reactivation must not restore a previous class assignment.
            session.execute(
                delete(ClassTeacherAssignment).where(
                    ClassTeacherAssignment.membership_id == membership.membership_id
                )
            )
            membership.is_active = True
        session.commit()
        return membership
    except Exception:
        session.rollback()
        raise


def revoke_school_teacher(
    session: Session, account: Account, school_id: UUID, teacher_account_id: UUID
) -> None:
    """Revoke one school teacher membership without affecting other roles or schools."""
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    try:
        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.account_id == teacher_account_id,
                SchoolMembership.role == SchoolRole.TEACHER,
            )
        )
        if membership is not None:
            membership.is_active = False
            session.execute(
                delete(ClassTeacherAssignment).where(
                    ClassTeacherAssignment.membership_id == membership.membership_id
                )
            )
        session.commit()
    except Exception:
        session.rollback()
        raise
