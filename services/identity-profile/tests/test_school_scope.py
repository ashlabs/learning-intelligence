"""Class and institutional authorization regression tests."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learner import Learner
from app.models.learner_access import LearnerAccess, LearnerAccessStatus, LearnerRole
from app.models.learning_context import LearningContext, LearningContextType
from app.models.outbox_event import OutboxEvent
from app.models.school import School, SchoolMembership, SchoolRole
from app.models.school_class import ClassEnrollment, ClassTeacherAssignment, SchoolClass
from app.schemas.events import EventType
from app.schemas.learning_context import LearningContextUpdate
from app.schemas.school import SchoolLearnerCreate
from app.services.learner import get_learner
from app.services.persona import list_account_personas
from app.services.learning_context import (
    create_learning_context,
    get_learning_context,
    list_learning_contexts,
    update_learning_context,
)
from app.services.school import (
    assign_class_teacher,
    create_school_class,
    list_class_learners,
    list_school_classes,
    list_school_staff,
)
from app.services.school_learning_context import resolve_class_context
from app.services.school_management import (
    create_enrolled_learner,
    enroll_school_learner,
    grant_school_teacher,
    list_school_learners,
    remove_class_enrollment,
    revoke_school_teacher,
)
from app.services.school_parent_access import (
    grant_school_parent_access,
    list_school_parent_access,
    revoke_school_parent_access,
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
            OutboxEvent.__table__,
            School.__table__,
            SchoolMembership.__table__,
            SchoolClass.__table__,
            ClassTeacherAssignment.__table__,
            ClassEnrollment.__table__,
            LearningContext.__table__,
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



def test_onboard_student_and_parent_without_expanding_admin_learning_access(session, demo):
    school, _, admin, _, _, _, _, classes, _ = demo
    student = Account(identity_provider_issuer="test", identity_provider_subject="new-student")
    parent = Account(identity_provider_issuer="test", identity_provider_subject="new-parent")
    session.add_all([student, parent])
    session.flush()
    request = SchoolLearnerCreate(
        display_name="New synthetic learner",
        student_account_id=student.account_id,
        parent_account_id=parent.account_id,
        timezone="America/Los_Angeles",
    )
    learner = create_enrolled_learner(
        session, admin, school.school_id, classes[0].class_id, request
    )

    assert get_learner(session, admin, learner.learner_id) is None
    assert get_learner(session, student, learner.learner_id) is not None
    assert get_learner(session, parent, learner.learner_id) is not None
    assert learner.learner_id in {
        item.learner_id for item in list_school_learners(session, admin, school.school_id)
    }
    event = session.scalar(select(OutboxEvent))
    assert event is not None
    assert event.event_type == EventType.LEARNER_CREATED.value
    assert event.payload["data"]["learner_id"] == str(learner.learner_id)


def test_onboarding_rejects_wrong_scope_and_uninitialized_accounts(session, demo):
    school, _, admin, teacher, _, _, _, classes, _ = demo
    request = SchoolLearnerCreate(
        display_name="Synthetic learner", student_account_id=uuid4()
    )
    with pytest.raises(LookupError):
        create_enrolled_learner(session, teacher, school.school_id, classes[0].class_id, request)
    with pytest.raises(LookupError):
        create_enrolled_learner(session, admin, school.school_id, classes[2].class_id, request)
    with pytest.raises(LookupError, match="not initialized"):
        create_enrolled_learner(session, admin, school.school_id, classes[0].class_id, request)
    assert session.scalar(select(OutboxEvent)) is None


def test_enrollment_only_accepts_existing_school_roster_and_preserves_learner(session, demo):
    school, _, admin, teacher, _, _, _, classes, learner = demo
    assigned, unassigned, foreign_class = classes
    unaffiliated = Learner(display_name="Outside learner", timezone="UTC", preferred_language="en")
    session.add(unaffiliated)
    session.commit()

    with pytest.raises(LookupError):
        enroll_school_learner(
            session, admin, school.school_id, unassigned.class_id, unaffiliated.learner_id
        )
    with pytest.raises(LookupError):
        enroll_school_learner(
            session, admin, school.school_id, foreign_class.class_id, learner.learner_id
        )
    with pytest.raises(LookupError):
        enroll_school_learner(
            session, teacher, school.school_id, unassigned.class_id, learner.learner_id
        )

    for _ in range(2):
        enroll_school_learner(
            session, admin, school.school_id, unassigned.class_id, learner.learner_id
        )

    assert len(list_school_learners(session, admin, school.school_id)) == 1
    assert len(
        list_class_learners(session, admin, school.school_id, unassigned.class_id, ADMIN)
    ) == 1

    remove_class_enrollment(
        session, admin, school.school_id, unassigned.class_id, learner.learner_id
    )
    assert (
        list_class_learners(session, admin, school.school_id, unassigned.class_id, ADMIN) == []
    )
    assert len(list_class_learners(session, admin, school.school_id, assigned.class_id, ADMIN)) == 1
    assert session.get(Learner, learner.learner_id) is not None


def test_teacher_revocation_is_school_local_and_does_not_restore_old_assignments(session, demo):
    school, other_school, admin, teacher, outsider, _, _, classes, _ = demo
    with pytest.raises(LookupError):
        grant_school_teacher(session, teacher, school.school_id, outsider.account_id)

    membership = grant_school_teacher(session, admin, school.school_id, outsider.account_id)
    assert membership.role == TEACHER
    assign_class_teacher(
        session, admin, school.school_id, classes[0].class_id, membership.membership_id
    )
    assert len(list_school_classes(session, outsider, school.school_id, TEACHER)) == 1

    revoke_school_teacher(session, admin, school.school_id, outsider.account_id)
    with pytest.raises(LookupError):
        list_school_classes(session, outsider, school.school_id, TEACHER)
    assert list_school_classes(session, outsider, other_school.school_id, TEACHER) == []

    grant_school_teacher(session, admin, school.school_id, outsider.account_id)
    assert list_school_classes(session, outsider, school.school_id, TEACHER) == []


def test_class_context_idempotence_and_personal_isolation(session, demo):
    school, _, admin, teacher, outsider, _, _, classes, learner = demo
    assigned, unassigned, _ = classes
    learner_id = learner.learner_id
    school_id = school.school_id
    class_id = assigned.class_id
    session.add(
        LearnerAccess(
            account_id=outsider.account_id, learner_id=learner_id, role=LearnerRole.STUDENT
        )
    )
    session.commit()
    personal = create_learning_context(
        session, outsider, learner_id, "Personal", LearningContextType.SELF_DIRECTED
    )
    assert resolve_class_context(session, teacher, school_id, class_id, learner_id, TEACHER) is None
    context = resolve_class_context(
        session, teacher, school_id, class_id, learner_id, TEACHER, create=True
    )
    assert context.school_class_id == class_id
    assert context.context_id != personal.context_id
    assert resolve_class_context(
        session, admin, school_id, class_id, learner_id, ADMIN, create=True
    ).context_id == context.context_id
    assert get_learner(session, teacher, learner_id) is None
    assert get_learning_context(session, teacher, learner_id, personal.context_id) is None
    assert {item.context_id for item in list_learning_contexts(session, outsider, learner_id)} == {
        personal.context_id, context.context_id
    }
    with pytest.raises(ValueError, match="managed by the institution"):
        update_learning_context(
            session, outsider, learner_id, context.context_id,
            LearningContextUpdate(display_name="Changed"),
        )
    for account, requested_class, role in (
        (teacher, unassigned.class_id, TEACHER),
        (teacher, class_id, ADMIN),
        (outsider, class_id, TEACHER),
        (admin, unassigned.class_id, ADMIN),
    ):
        with pytest.raises(LookupError):
            resolve_class_context(
                session, account, school_id, requested_class, learner_id, role, create=True
            )


def test_class_context_access_revoked_on_unenrollment(session, demo):
    school, _, admin, teacher, _, _, _, classes, learner = demo
    assigned, _, _ = classes
    context = resolve_class_context(
        session, teacher, school.school_id, assigned.class_id, learner.learner_id,
        TEACHER, create=True,
    )
    context_id = context.context_id
    remove_class_enrollment(session, admin, school.school_id, assigned.class_id, learner.learner_id)
    with pytest.raises(LookupError):
        resolve_class_context(
            session, teacher, school.school_id, assigned.class_id, learner.learner_id, TEACHER
        )
    assert session.get(LearningContext, context_id) is not None


def test_existing_learner_parent_grant_revoke_and_relink(session, demo):
    school, _, admin, _, student, _, _, _, learner = demo
    parent = Account(identity_provider_issuer="test", identity_provider_subject="parent-new")
    session.add(parent)
    session.flush()
    student_access = LearnerAccess(
        account_id=student.account_id, learner_id=learner.learner_id, role=LearnerRole.STUDENT,
    )
    session.add(student_access)
    session.commit()
    context = create_learning_context(
        session, student, learner.learner_id, "Personal", LearningContextType.SELF_DIRECTED,
    )
    learner_id, school_id, parent_id, context_id = (
        learner.learner_id, school.school_id, parent.account_id, context.context_id,
    )
    assert get_learner(session, parent, learner_id) is None

    link = grant_school_parent_access(session, admin, school_id, learner_id, parent_id)
    link_id = link.learner_access_id
    assert grant_school_parent_access(session, admin, school_id, learner_id, parent_id).learner_access_id == link_id
    assert get_learner(session, parent, learner_id) is not None
    unrelated = Learner(display_name="Unrelated learner", timezone="UTC", preferred_language="en")
    session.add(unrelated)
    session.flush()
    assert get_learner(session, parent, unrelated.learner_id) is None
    assert get_learning_context(session, parent, learner_id, context_id) is not None
    assert any(persona.role == "parent" for persona in list_account_personas(session, parent))
    # Management does not itself establish a personal learning relationship.
    assert get_learner(session, admin, learner_id) is None
    assert len(list_school_parent_access(session, admin, school_id, learner_id)) == 1

    for _ in range(2):
        revoke_school_parent_access(session, admin, school_id, learner_id, parent_id)
    assert get_learner(session, parent, learner_id) is None
    assert get_learning_context(session, parent, learner_id, context_id) is None
    assert all(persona.role != "parent" for persona in list_account_personas(session, parent))
    relationship = list_school_parent_access(session, admin, school_id, learner_id)[0]
    assert relationship.status == LearnerAccessStatus.REVOKED
    assert relationship.learner_access_id == link_id
    assert student_access.status == LearnerAccessStatus.ACTIVE
    assert session.get(LearningContext, context_id) is not None
    assert session.get(Learner, learner_id) is not None

    relinked = grant_school_parent_access(session, admin, school_id, learner_id, parent_id)
    assert relinked.status == LearnerAccessStatus.ACTIVE
    assert relinked.learner_access_id == link_id


def test_parent_access_requires_authorized_administrator_and_local_roster(session, demo):
    school, other_school, admin, teacher, outsider, _, _, _, learner = demo
    session.add(SchoolMembership(
        account_id=outsider.account_id, school_id=other_school.school_id, role=ADMIN,
    ))
    session.commit()
    learner_id = learner.learner_id

    for actor, school_id in (
        (teacher, school.school_id),
        (outsider, school.school_id),
        (outsider, other_school.school_id),
        (admin, other_school.school_id),
    ):
        with pytest.raises(LookupError):
            list_school_parent_access(session, actor, school_id, learner_id)
        with pytest.raises(LookupError):
            grant_school_parent_access(session, actor, school_id, learner_id, teacher.account_id)
        with pytest.raises(LookupError):
            revoke_school_parent_access(session, actor, school_id, learner_id, teacher.account_id)

    with pytest.raises(LookupError, match="active roster"):
        grant_school_parent_access(session, admin, school.school_id, uuid4(), teacher.account_id)
    with pytest.raises(LookupError, match="not initialized"):
        grant_school_parent_access(session, admin, school.school_id, learner_id, uuid4())
    with pytest.raises(LookupError, match="different administrator"):
        grant_school_parent_access(session, admin, school.school_id, learner_id, admin.account_id)
    teacher.status = AccountStatus.SUSPENDED
    session.commit()
    with pytest.raises(LookupError, match="not initialized or active"):
        grant_school_parent_access(session, admin, school.school_id, learner_id, teacher.account_id)
    assert list_school_parent_access(session, admin, school.school_id, learner_id) == []


def test_parent_access_management_denied_after_unenrollment(session, demo):
    school, _, admin, teacher, _, _, _, classes, learner = demo
    learner_id = learner.learner_id
    grant_school_parent_access(session, admin, school.school_id, learner_id, teacher.account_id)
    remove_class_enrollment(session, admin, school.school_id, classes[0].class_id, learner_id)

    with pytest.raises(LookupError):
        list_school_parent_access(session, admin, school.school_id, learner_id)
    with pytest.raises(LookupError):
        revoke_school_parent_access(session, admin, school.school_id, learner_id, teacher.account_id)
    assert get_learner(session, teacher, learner_id) is not None


def test_multi_institution_learner_cannot_have_global_parent_access_changed(session, demo):
    school, _, admin, teacher, _, _, _, classes, learner = demo
    foreign_class = classes[2]
    learner_id = learner.learner_id
    session.add(ClassEnrollment(class_id=foreign_class.class_id, learner_id=learner_id))
    session.commit()

    with pytest.raises(LookupError, match="cannot be managed"):
        list_school_parent_access(session, admin, school.school_id, learner_id)
    with pytest.raises(LookupError, match="cannot be managed"):
        grant_school_parent_access(session, admin, school.school_id, learner_id, teacher.account_id)
    with pytest.raises(LookupError, match="cannot be managed"):
        revoke_school_parent_access(session, admin, school.school_id, learner_id, teacher.account_id)


def test_prior_foreign_school_context_blocks_global_parent_change(session, demo):
    school, _, admin, teacher, _, _, _, classes, learner = demo
    session.add(LearningContext(
        learner_id=learner.learner_id, school_class_id=classes[2].class_id,
        display_name="Prior school", context_type=LearningContextType.SCHOOL,
    ))
    session.commit()
    with pytest.raises(LookupError, match="cannot be managed"):
        grant_school_parent_access(session, admin, school.school_id, learner.learner_id, teacher.account_id)


def test_parent_revocation_does_not_revoke_student_role(session, demo):
    school, _, admin, _, student, _, _, _, learner = demo
    session.add(LearnerAccess(
        account_id=student.account_id, learner_id=learner.learner_id, role=LearnerRole.STUDENT,
    ))
    session.commit()
    grant_school_parent_access(session, admin, school.school_id, learner.learner_id, student.account_id)
    revoke_school_parent_access(session, admin, school.school_id, learner.learner_id, student.account_id)
    assert get_learner(session, student, learner.learner_id) is not None
    roles = [persona.role for persona in list_account_personas(session, student)]
    assert "student" in roles
    assert "parent" not in roles


def test_parent_management_endpoints_require_authentication():
    path = f"/api/v1/schools/{uuid4()}/learners/{uuid4()}/parents"
    with TestClient(create_app()) as client:
        assert client.get(path).status_code == 401
        assert client.put(f"{path}/{uuid4()}").status_code == 401
        assert client.delete(f"{path}/{uuid4()}").status_code == 401
