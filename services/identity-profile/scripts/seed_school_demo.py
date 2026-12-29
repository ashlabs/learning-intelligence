"""Trusted local bootstrap for synthetic school demonstration data.

Run explicitly with an existing active account and optional pseudonymous learners
already linked to that account. Never use real student records.
"""

import argparse
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings
from app.models.account import Account, AccountStatus
from app.models.learner import Learner, LearnerStatus
from app.models.learner_access import LearnerAccess, LearnerAccessStatus
from app.models.school import School, SchoolMembership, SchoolRole
from app.models.school_class import ClassEnrollment, ClassTeacherAssignment, SchoolClass

SCHOOL_NAME = "Learning Intelligence Demo School"
CLASS_NAME = "Grade 7 Mathematics"


def seed_demo(session: Session, account_id: UUID, learner_ids: list[UUID]) -> tuple[UUID, UUID]:
    """Add scoped demo memberships and selected synthetic enrollments atomically."""
    account = session.get(Account, account_id)
    if account is None or account.status != AccountStatus.ACTIVE:
        raise ValueError("An existing active demo account is required")

    school_id = uuid5(NAMESPACE_URL, f"urn:learning-intelligence:school-demo:{account_id}")

    # Require an active existing personal relationship; never import arbitrary learners.
    for learner_id in learner_ids:
        eligible = session.scalar(
            select(Learner.learner_id)
            .join(LearnerAccess, LearnerAccess.learner_id == Learner.learner_id)
            .where(
                Learner.learner_id == learner_id,
                Learner.status == LearnerStatus.ACTIVE,
                LearnerAccess.account_id == account_id,
                LearnerAccess.status == LearnerAccessStatus.ACTIVE,
            )
        )
        if eligible is None:
            raise ValueError(f"Learner {learner_id} is not accessible to the demo account")

        other_enrollment = session.scalar(
            select(ClassEnrollment.learner_id)
            .join(SchoolClass, SchoolClass.class_id == ClassEnrollment.class_id)
            .where(
                ClassEnrollment.learner_id == learner_id,
                SchoolClass.school_id != school_id,
            )
        )
        if other_enrollment is not None:
            raise ValueError(f"Learner {learner_id} is already enrolled in another institution")

    school = session.get(School, school_id)
    if school is None:
        school = School(school_id=school_id, display_name=SCHOOL_NAME)
        session.add(school)
        session.flush()
    elif not school.is_active or school.display_name != SCHOOL_NAME:
        raise ValueError("Existing demo school is inactive or has been renamed")

    memberships = {}
    for role in (SchoolRole.ADMINISTRATOR, SchoolRole.TEACHER):
        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.account_id == account_id,
                SchoolMembership.role == role,
            )
        )
        if membership is None:
            membership = SchoolMembership(school_id=school_id, account_id=account_id, role=role)
            session.add(membership)
            session.flush()
        elif not membership.is_active:
            raise ValueError(f"Existing {role.value} membership is inactive")

        memberships[role] = membership.membership_id

    school_class = session.scalar(
        select(SchoolClass).where(
            SchoolClass.school_id == school_id,
            SchoolClass.display_name == CLASS_NAME,
        )
    )
    if school_class is None:
        school_class = SchoolClass(school_id=school_id, display_name=CLASS_NAME)
        session.add(school_class)
        session.flush()
    elif not school_class.is_active:
        raise ValueError("Existing demo class is inactive")

    teacher_id = memberships[SchoolRole.TEACHER]
    class_id = school_class.class_id
    if session.get(ClassTeacherAssignment, (class_id, teacher_id)) is None:
        session.add(ClassTeacherAssignment(class_id=class_id, membership_id=teacher_id))

    for learner_id in dict.fromkeys(learner_ids):
        if session.get(ClassEnrollment, (class_id, learner_id)) is None:
            session.add(ClassEnrollment(class_id=class_id, learner_id=learner_id))

    session.flush()
    return school_id, class_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", type=UUID, required=True)
    parser.add_argument("--learner-id", type=UUID, action="append", default=[])
    parser.add_argument("--confirm-synthetic-demo", action="store_true", required=True)
    args = parser.parse_args()

    engine = create_engine(DatabaseSettings().connection_url())
    try:
        with Session(engine) as session, session.begin():
            school_id, class_id = seed_demo(session, args.account_id, args.learner_id)
    finally:
        engine.dispose()

    print(f"Demo school: {school_id}")
    print(f"Demo class: {class_id}")
    print(f"Selected enrollments: {len(set(args.learner_id))}")
    print("Sign in with the selected account to see its school personas.")


if __name__ == "__main__":
    main()
