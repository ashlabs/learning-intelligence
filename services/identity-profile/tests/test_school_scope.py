"""Class and institutional authorization regression tests."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.main import create_app
from app.models.account import Account
from app.models.learner import Learner
from app.models.learner_access import LearnerAccess, LearnerRole
from app.models.school import School, SchoolMembership, SchoolRole
from app.models.school_class import ClassEnrollment, ClassTeacherAssignment, SchoolClass
from app.services.school import (
    assign_class_teacher,
    create_school_class,
    list_class_learners,
    list_school_classes,
    list_school_staff,
)
from scripts.seed_school_demo import seed_demo

ADMIN = SchoolRole.ADMINISTRATOR
TEACHER = SchoolRole.TEACHER


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        execution_options={"schema_translate_map": {"identity_profile": None}},
    )
    Base.metadata.create_all(
        engine,
        tables=[
            Account.__table__,
            Learner.__table__,
            LearnerAccess.__table__,
            School.__table__,
            SchoolMembership.__table__,
            SchoolClass.__table__,
            ClassTeacherAssignment.__table__,
            ClassEnrollment.__table__,
        ],
    )
    try:
        with Session(engine) as database:
            yield database
    finally:
        engine.dispose()


@pytest.fixture
def demo(session):
    school = School(display_name="School A")
    other_school = School(display_name="School B")
    admin = Account(identity_provider_issuer="test", identity_provider_subject="admin")
    teacher = Account(identity_provider_issuer="test", identity_provider_subject="teacher")
    outsider = Account(identity_provider_issuer="test", identity_provider_subject="outsider")
    learner = Learner(display_name="Demo learner", timezone="UTC", preferred_language="en")
    session.add_all([school, other_school, admin, teacher, outsider, learner])
    session.flush()
    admin_grant = SchoolMembership(
        account_id=admin.account_id, school_id=school.school_id, role=ADMIN
    )
    teacher_grant = SchoolMembership(
        account_id=teacher.account_id, school_id=school.school_id, role=TEACHER
    )
    outsider_grant = SchoolMembership(
        account_id=outsider.account_id, school_id=other_school.school_id, role=TEACHER
    )
    assigned = SchoolClass(school_id=school.school_id, display_name="Assigned class")
    unassigned = SchoolClass(school_id=school.school_id, display_name="Other class")
    foreign_class = SchoolClass(school_id=other_school.school_id, display_name="Foreign class")
    session.add_all(
        [admin_grant, teacher_grant, outsider_grant, assigned, unassigned, foreign_class]
    )
    session.flush()
    session.add_all(
        [
            ClassTeacherAssignment(
                class_id=assigned.class_id, membership_id=teacher_grant.membership_id
            ),
            ClassEnrollment(class_id=assigned.class_id, learner_id=learner.learner_id),
        ]
    )
    session.commit()
    return school, other_school, admin, teacher, outsider, teacher_grant, outsider_grant, (
        assigned, unassigned, foreign_class
    ), learner


def test_persona_scopes(session, demo):
    school, other_school, admin, teacher, outsider, *_ = demo
    assert len(list_school_classes(session, admin, school.school_id, ADMIN)) == 2
    assert [
        c.display_name
        for c in list_school_classes(session, teacher, school.school_id, TEACHER)
    ] == ["Assigned class"]

    for account, school_id, role in (
        (teacher, school.school_id, ADMIN),
        (admin, other_school.school_id, ADMIN),
        (outsider, school.school_id, TEACHER),
    ):
        with pytest.raises(LookupError):
            list_school_classes(session, account, school_id, role)


def test_roster_scope(session, demo):
    school, other_school, admin, teacher, _, _, _, classes, learner = demo
    assigned, unassigned, foreign_class = classes
    assert list_class_learners(
        session, teacher, school.school_id, assigned.class_id, TEACHER
    )[0].learner_id == learner.learner_id
    assert list_class_learners(
        session, admin, school.school_id, assigned.class_id, ADMIN
    )[0].learner_id == learner.learner_id

    with pytest.raises(LookupError):
        list_class_learners(session, teacher, school.school_id, unassigned.class_id, TEACHER)
    with pytest.raises(LookupError):
        list_class_learners(session, admin, school.school_id, foreign_class.class_id, ADMIN)
    with pytest.raises(LookupError):
        list_class_learners(session, admin, other_school.school_id, foreign_class.class_id, ADMIN)


def test_administrator_class_management(session, demo):
    school, other_school, admin, teacher, _, teacher_grant, outsider_grant, _, _ = demo
    created = create_school_class(session, admin, school.school_id, "New class")
    assert created.school_id == school.school_id

    with pytest.raises(ValueError):
        create_school_class(session, admin, school.school_id, "New class")
    with pytest.raises(LookupError):
        create_school_class(session, teacher, school.school_id, "Forbidden")
    with pytest.raises(LookupError):
        create_school_class(session, admin, other_school.school_id, "Foreign")

    with pytest.raises(LookupError):
        assign_class_teacher(
            session, admin, school.school_id, created.class_id, outsider_grant.membership_id
        )
    for _ in range(2):
        assign_class_teacher(
            session, admin, school.school_id, created.class_id, teacher_grant.membership_id
        )

    assert len(list_school_classes(session, teacher, school.school_id, TEACHER)) == 2
    assert len(list_school_staff(session, admin, school.school_id)) == 2
    with pytest.raises(LookupError):
        list_school_staff(session, teacher, school.school_id)


def test_revocation_and_inactive_classes(session, demo):
    school, _, admin, teacher, _, teacher_grant, _, classes, _ = demo
    assigned, _, _ = classes
    assigned.is_active = False
    session.commit()
    assert list_school_classes(session, teacher, school.school_id, TEACHER) == []

    teacher_grant.is_active = False
    session.commit()
    with pytest.raises(LookupError):
        list_school_classes(session, teacher, school.school_id, TEACHER)

    school.is_active = False
    session.commit()
    with pytest.raises(LookupError):
        list_school_classes(session, admin, school.school_id, ADMIN)


def test_school_endpoints_require_authentication():
    with TestClient(create_app()) as client:
        assert client.get(f"/api/v1/schools/{uuid4()}/classes?role=teacher").status_code == 401

def test_demo_seed_is_idempotent(session):
    account = Account(identity_provider_issuer="test", identity_provider_subject="demo")
    learner = Learner(display_name="Synthetic learner", timezone="UTC", preferred_language="en")
    session.add_all([account, learner])
    session.flush()
    session.add(
        LearnerAccess(
            account_id=account.account_id, learner_id=learner.learner_id, role=LearnerRole.STUDENT
        )
    )
    session.flush()

    school_id, class_id = seed_demo(session, account.account_id, [learner.learner_id])
    assert seed_demo(session, account.account_id, [learner.learner_id]) == (school_id, class_id)
    assert len(list_school_staff(session, account, school_id)) == 2
    assert len(list_school_classes(session, account, school_id, TEACHER)) == 1
    assert [
        p.learner_id
        for p in list_class_learners(session, account, school_id, class_id, ADMIN)
    ] == [learner.learner_id]


def test_demo_seed_rejects_unlinked_and_foreign_enrollment(session, demo):
    _, _, admin, _, _, _, _, _, learner = demo
    with pytest.raises(ValueError, match="not accessible"):
        seed_demo(session, admin.account_id, [learner.learner_id])

    session.add(
        LearnerAccess(
            account_id=admin.account_id, learner_id=learner.learner_id, role=LearnerRole.PARENT
        )
    )
    session.flush()
    with pytest.raises(ValueError, match="already enrolled"):
        seed_demo(session, admin.account_id, [learner.learner_id])
