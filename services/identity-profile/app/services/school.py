"""Institution-scoped class operations and authorization."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.school import School, SchoolMembership, SchoolRole
from app.models.school_class import ClassEnrollment, ClassTeacherAssignment, SchoolClass


def require_school_membership(
    session: Session, account: Account, school_id: UUID, role: SchoolRole
) -> SchoolMembership:
    """Resolve the requested persona in an active institution."""
    if account.status != AccountStatus.ACTIVE:
        raise LookupError("School not accessible")

    membership = session.scalar(
        select(SchoolMembership)
        .join(School, SchoolMembership.school_id == School.school_id)
        .where(
            SchoolMembership.school_id == school_id,
            SchoolMembership.account_id == account.account_id,
            SchoolMembership.role == role,
            SchoolMembership.is_active.is_(True),
            School.is_active.is_(True),
        )
    )
    if membership is None:
        raise LookupError("School not accessible")

    return membership


def scoped_classes(membership: SchoolMembership):
    """Administrators see their school's classes; teachers only their assignments."""
    statement = select(SchoolClass).where(
        SchoolClass.school_id == membership.school_id,
        SchoolClass.is_active.is_(True),
    )

    if membership.role == SchoolRole.TEACHER:
        statement = statement.join(
            ClassTeacherAssignment,
            ClassTeacherAssignment.class_id == SchoolClass.class_id,
        ).where(ClassTeacherAssignment.membership_id == membership.membership_id)

    return statement


def list_school_classes(
    session: Session, account: Account, school_id: UUID, role: SchoolRole
) -> list[SchoolClass]:
    membership = require_school_membership(session, account, school_id, role)
    return list(
        session.scalars(
            scoped_classes(membership).order_by(SchoolClass.display_name, SchoolClass.class_id)
        ).all()
    )


def get_scoped_class(
    session: Session, membership: SchoolMembership, class_id: UUID
) -> SchoolClass:
    school_class = session.scalar(
        scoped_classes(membership).where(SchoolClass.class_id == class_id)
    )
    if school_class is None:
        raise LookupError("Class not accessible")
    return school_class


def list_class_learners(
    session: Session, account: Account, school_id: UUID, class_id: UUID, role: SchoolRole
) -> list[Learner]:
    membership = require_school_membership(session, account, school_id, role)
    school_class = get_scoped_class(session, membership, class_id)
    return list(
        session.scalars(
            select(Learner)
            .join(ClassEnrollment, ClassEnrollment.learner_id == Learner.learner_id)
            .where(
                ClassEnrollment.class_id == school_class.class_id,
                Learner.status == LearnerStatus.ACTIVE,
            )
            .order_by(Learner.display_name, Learner.learner_id)
        ).all()
    )


def create_school_class(
    session: Session, account: Account, school_id: UUID, display_name: str
) -> SchoolClass:
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)

    school_class = SchoolClass(school_id=school_id, display_name=display_name)
    try:
        session.add(school_class)
        session.commit()
        return school_class
    except IntegrityError as error:
        session.rollback()
        existing = session.scalar(
            select(SchoolClass.class_id).where(
                SchoolClass.school_id == school_id,
                SchoolClass.display_name == display_name,
            )
        )
        if existing is not None:
            raise ValueError("A class with that name already exists in this school") from error
        raise
    except Exception:
        session.rollback()
        raise


def list_school_staff(
    session: Session, account: Account, school_id: UUID
) -> list[SchoolMembership]:
    require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    return list(
        session.scalars(
            select(SchoolMembership)
            .join(Account, SchoolMembership.account_id == Account.account_id)
            .where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.is_active.is_(True),
                Account.status == AccountStatus.ACTIVE,
            )
            .order_by(SchoolMembership.role, SchoolMembership.membership_id)
        ).all()
    )


def assign_class_teacher(
    session: Session, account: Account, school_id: UUID, class_id: UUID, membership_id: UUID
) -> None:
    """Assign an active teacher from the same school; repeated requests are safe."""
    admin = require_school_membership(session, account, school_id, SchoolRole.ADMINISTRATOR)
    school_class = get_scoped_class(session, admin, class_id)
    teacher = session.scalar(
        select(SchoolMembership)
        .join(Account, SchoolMembership.account_id == Account.account_id)
        .where(
            SchoolMembership.membership_id == membership_id,
            SchoolMembership.school_id == school_id,
            SchoolMembership.role == SchoolRole.TEACHER,
            SchoolMembership.is_active.is_(True),
            Account.status == AccountStatus.ACTIVE,
        )
    )
    if teacher is None:
        raise LookupError("Teacher membership not accessible")

    key = (school_class.class_id, teacher.membership_id)
    if session.get(ClassTeacherAssignment, key) is not None:
        return

    try:
        session.add(ClassTeacherAssignment(class_id=key[0], membership_id=key[1]))
        session.commit()
    except IntegrityError:
        session.rollback()
        if session.get(ClassTeacherAssignment, key) is None:
            raise
    except Exception:
        session.rollback()
        raise
