from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import curriculum_progress
from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations import curriculum_intelligence, identity_profile
from app.integrations.curriculum_intelligence import (
    AssociatedCurriculum,
    CurriculumIntegrationError,
)
from app.integrations.identity_profile import (
    LearnerContextNotFoundError,
    SchoolProgressScope,
    VerifiedLearnerContext,
)

LEARNER, CONTEXT, SCHOOL, CLASS, ASSOCIATION, CURRICULUM = (uuid4() for _ in range(6))
URL = (
    f"/api/v1/learners/{LEARNER}/curriculum-associations/{ASSOCIATION}/school-progress"
)
PARAMS = {"context_id": str(CONTEXT), "school_id": str(SCHOOL),
          "class_id": str(CLASS), "role": "teacher"}
HEADERS = {"Authorization": "Bearer demo-token"}


def associated(status="active"):
    return AssociatedCurriculum.model_validate({
        "learner_id": LEARNER,
        "association": {
            "curriculum_association_id": ASSOCIATION, "curriculum_id": CURRICULUM,
            "learning_context_id": CONTEXT, "status": status,
        },
        "published": {
            "curriculum": {"curriculum_id": CURRICULUM, "draft_revision": 4, "status": "approved"},
            "skill_mappings": {"curriculum_id": CURRICULUM, "draft_revision": 4, "objectives": []},
        },
    })


@pytest.fixture
def api(monkeypatch):
    app = FastAPI()
    app.include_router(curriculum_progress.router)
    session = SimpleNamespace(scalars=Mock(return_value=[]))
    app.dependency_overrides[get_active_account] = lambda: SimpleNamespace(account_id=uuid4())
    app.dependency_overrides[get_database_session] = lambda: session
    identity = Mock(return_value=VerifiedLearnerContext(
        learner_id=LEARNER, context_id=CONTEXT, learner_status="active", context_status="active",
    ))
    curriculum = Mock(return_value=associated())
    monkeypatch.setattr(curriculum_progress, "resolve_school_learner_context", identity)
    monkeypatch.setattr(curriculum_progress, "resolve_associated_curriculum", curriculum)
    with TestClient(app) as client:
        yield client, session, identity, curriculum


def test_school_progress_forwards_complete_verified_scope(api):
    client, session, identity, curriculum = api
    response = client.get(URL, params=PARAMS, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["learner_id"] == str(LEARNER)
    assert response.json()["curriculum_revision"] == 4
    assert identity.call_args.args[-1] == SchoolProgressScope(SCHOOL, CLASS, "teacher")
    assert curriculum.call_args.kwargs["school_scope"] == SchoolProgressScope(SCHOOL, CLASS, "teacher")
    session.scalars.assert_called_once()


def test_denied_class_context_cannot_reach_curriculum_or_db(api):
    client, session, identity, curriculum = api
    identity.side_effect = LearnerContextNotFoundError()
    assert client.get(URL, params=PARAMS, headers=HEADERS).status_code == 404
    curriculum.assert_not_called()
    session.scalars.assert_not_called()


def test_association_authorization_denial_cannot_reach_db(api):
    client, session, _, curriculum = api
    curriculum.side_effect = CurriculumIntegrationError(404, "Association inaccessible")
    assert client.get(URL, params=PARAMS, headers=HEADERS).status_code == 404
    session.scalars.assert_not_called()


def test_inactive_assignment_cannot_reach_db(api):
    client, session, _, curriculum = api
    curriculum.return_value = associated("archived")
    assert client.get(URL, params=PARAMS, headers=HEADERS).status_code == 404
    session.scalars.assert_not_called()


def test_missing_school_scope_cannot_fall_back_to_personal_access(api):
    client, session, identity, curriculum = api
    assert client.get(URL, params={"context_id": str(CONTEXT)}, headers=HEADERS).status_code == 422
    identity.assert_not_called()
    curriculum.assert_not_called()
    session.scalars.assert_not_called()


@pytest.mark.parametrize("changed", [
    {"context_id": uuid4()}, {"learner_id": uuid4()}, {"school_class_id": uuid4()},
    {"status": "archived"},
])
def test_identity_rejects_mismatched_personal_or_inactive_context(monkeypatch, changed):
    payload = {"learner_id": LEARNER, "context_id": CONTEXT, "school_class_id": CLASS,
               "status": "active", **changed}
    monkeypatch.setattr(identity_profile, "_retrieve_authorized_resource", Mock(return_value=payload))
    with pytest.raises(LearnerContextNotFoundError):
        identity_profile.resolve_school_learner_context(
            "token", SimpleNamespace(base_url="http://identity"),
            LEARNER, CONTEXT, SchoolProgressScope(SCHOOL, CLASS, "teacher"),
        )


def test_identity_null_context_is_not_authorized(monkeypatch):
    monkeypatch.setattr(identity_profile, "_retrieve_authorized_resource", Mock(return_value=None))
    with pytest.raises(LearnerContextNotFoundError):
        identity_profile.resolve_school_learner_context(
            "token", SimpleNamespace(base_url="http://identity"),
            LEARNER, CONTEXT, SchoolProgressScope(SCHOOL, CLASS, "teacher"),
        )


def test_curriculum_request_forwards_the_school_scope(monkeypatch):
    get = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: associated().model_dump()))
    monkeypatch.setattr(curriculum_intelligence.httpx2, "get", get)
    result = curriculum_intelligence.resolve_associated_curriculum(
        "token", SimpleNamespace(base_url="http://curriculum", timeout=5),
        LEARNER, CONTEXT, ASSOCIATION, school_scope=SchoolProgressScope(SCHOOL, CLASS, "teacher"),
    )
    assert result.learner_id == LEARNER
    assert parse_qs(urlsplit(get.call_args.args[0]).query) == {
        "school_id": [str(SCHOOL)], "class_id": [str(CLASS)], "role": ["teacher"],
    }
