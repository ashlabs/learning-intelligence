"""Verify persona discovery and its authenticated API contract."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.base import Base
from app.database.dependencies import get_database_session
from app.main import create_app
from app.models.account import Account, AccountStatus
from app.models.learner import Learner
from app.models.learner_access import LearnerAccess, LearnerAccessStatus, LearnerRole
from app.models.school import School, SchoolMembership, SchoolRole
from app.schemas.account import AccountPersonaResponse
from app.services.persona import list_account_personas

ENDPOINT = "/api/v1/accounts/me/personas"


@pytest.fixture
def session():
    """Run actual discovery queries in an isolated in-memory database."""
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
        ],
    )
    try:
        with Session(engine) as database:
            yield database
    finally:
        engine.dispose()


def create_account(session):
    account = Account(
        identity_provider_issuer="https://test.example",
        identity_provider_subject=str(uuid4()),
    )
    session.add(account)
    session.flush()
    return account


def create_learner(session):
    learner = Learner(
        display_name="Synthetic learner",
        timezone="UTC",
        preferred_language="en",
    )
    session.add(learner)
    session.flush()
    return learner


def test_personas_are_account_scoped_and_active(session):
    account = create_account(session)
    other_account = create_account(session)
    learner = create_learner(session)
    second_learner = create_learner(session)
    school = School(display_name="Demo School")
    other_school = School(display_name="Other School")
    inactive_school = School(display_name="Inactive School", is_active=False)
    session.add_all([school, other_school, inactive_school])
    session.flush()

    session.add_all(
        [
            LearnerAccess(
                learner_id=learner.learner_id,
                account_id=account.account_id,
                role=LearnerRole.PARENT,
            ),
            LearnerAccess(
                learner_id=second_learner.learner_id,
                account_id=account.account_id,
                role=LearnerRole.PARENT,
            ),
            LearnerAccess(
                learner_id=learner.learner_id,
                account_id=account.account_id,
                role=LearnerRole.STUDENT,
                status=LearnerAccessStatus.REVOKED,
            ),
            LearnerAccess(
                learner_id=learner.learner_id,
                account_id=other_account.account_id,
                role=LearnerRole.STUDENT,
            ),
            SchoolMembership(
                account_id=account.account_id,
                school_id=school.school_id,
                role=SchoolRole.TEACHER,
            ),
            SchoolMembership(
                account_id=account.account_id,
                school_id=school.school_id,
                role=SchoolRole.ADMINISTRATOR,
            ),
            SchoolMembership(
                account_id=account.account_id,
                school_id=other_school.school_id,
                role=SchoolRole.ADMINISTRATOR,
                is_active=False,
            ),
            SchoolMembership(
                account_id=account.account_id,
                school_id=inactive_school.school_id,
                role=SchoolRole.TEACHER,
            ),
            SchoolMembership(
                account_id=other_account.account_id,
                school_id=other_school.school_id,
                role=SchoolRole.ADMINISTRATOR,
            ),
        ]
    )
    session.flush()

    personas = list_account_personas(session, account)
    assert {(p.role, p.school_id) for p in personas} == {
        ("parent", None),
        ("teacher", school.school_id),
        ("administrator", school.school_id),
    }
    assert len(personas) == 3
    assert all(p.school_name == school.display_name for p in personas if p.school_id)

    other_personas = list_account_personas(session, other_account)
    assert {(p.role, p.school_id) for p in other_personas} == {
        ("student", None),
        ("administrator", other_school.school_id),
    }


def test_no_relationships_return_no_personas(session):
    assert list_account_personas(session, create_account(session)) == []


def test_inactive_account_cannot_resolve_personas(session):
    account = create_account(session)
    account.status = AccountStatus.DEACTIVATED

    with pytest.raises(PermissionError):
        list_account_personas(session, account)


def test_persona_endpoint_requires_authentication():
    with TestClient(create_app()) as client:
        assert client.get(ENDPOINT).status_code == 401


def test_persona_endpoint_returns_authenticated_account_personas(monkeypatch):
    account = Account(account_id=uuid4(), status=AccountStatus.ACTIVE)
    application = create_app()
    application.dependency_overrides[get_active_account] = lambda: account
    application.dependency_overrides[get_database_session] = lambda: None

    school_id = uuid4()

    def discover_personas(_session, current_account):
        assert current_account is account
        return [
            AccountPersonaResponse(
                role="teacher", school_id=school_id, school_name="Demo School"
            )
        ]

    monkeypatch.setattr("app.api.account.list_account_personas", discover_personas)
    with TestClient(application) as client:
        response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert response.json() == [
        {"role": "teacher", "school_id": str(school_id), "school_name": "Demo School"}
    ]
