"""Parent check access is read-only and bound to the authenticated relationship."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api import assigned_check
from app.integrations import assessment_context, identity_profile


@pytest.mark.parametrize("mismatch", ["account", "learner", "revoked", "student"])
def test_parent_relationship_must_match_active_account_learner_and_role(monkeypatch, mismatch):
    learner, account = uuid4(), uuid4()
    data = {"learner_id": learner, "account_id": account, "role": "parent", "status": "active"}
    if mismatch == "account":
        data["account_id"] = uuid4()
    elif mismatch == "learner":
        data["learner_id"] = uuid4()
    elif mismatch == "revoked":
        data["status"] = "revoked"
    else:
        data["role"] = "student"

    def retrieve(token, settings, url):
        assert token == "token"
        assert url.endswith(f"/learners/{learner}/access")
        return [data]

    monkeypatch.setattr(identity_profile, "_retrieve_authorized_resource", retrieve)
    with pytest.raises(identity_profile.LearnerContextAccessDeniedError):
        identity_profile.require_parent_access(
            "token", SimpleNamespace(base_url="http://identity"), learner, account,
        )


def test_active_parent_access_does_not_grant_student_participation(monkeypatch):
    learner, account = uuid4(), uuid4()
    monkeypatch.setattr(identity_profile, "_retrieve_authorized_resource", lambda *args: [
        {"learner_id": learner, "account_id": account, "role": "parent", "status": "active"},
    ])
    settings = SimpleNamespace(base_url="http://identity")
    identity_profile.require_parent_access("token", settings, learner, account)
    with pytest.raises(identity_profile.LearnerContextAccessDeniedError):
        identity_profile.require_student_access("token", settings, learner, account)


def test_parent_denial_stops_before_curriculum_or_check_query(monkeypatch):
    learner, context, association, account = uuid4(), uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(assessment_context, "IdentityProfileSettings", lambda: object())
    monkeypatch.setattr(assessment_context, "resolve_learner_context", lambda *args: SimpleNamespace(
        learner_status="active", context_status="active",
    ))

    def denied(token, settings, learner_id, account_id):
        assert (learner_id, account_id) == (learner, account)
        raise identity_profile.LearnerContextAccessDeniedError()

    def forbidden(*args, **kwargs):
        pytest.fail("Denied parent must not reach curriculum or assessment data")

    monkeypatch.setattr(assessment_context, "require_parent_access", denied)
    monkeypatch.setattr(assessment_context.httpx2, "get", forbidden)
    monkeypatch.setattr(assigned_check, "scope_has_been_deleted", forbidden)
    with pytest.raises(HTTPException) as error:
        assigned_check.list_parent_checks(
            learner, context, association, SimpleNamespace(scalars=forbidden),
            SimpleNamespace(account_id=account), "token",
        )
    assert error.value.status_code == 403


def test_parent_route_uses_authenticated_account_and_exact_check_scope(monkeypatch):
    learner, context, association, account = uuid4(), uuid4(), uuid4(), uuid4()
    check = object()

    def resolve(token, learner_id, context_id, association_id, **kwargs):
        assert token == "token"
        assert (learner_id, context_id, association_id) == (learner, context, association)
        assert kwargs["parent_account_id"] == account
        assert kwargs["student_account_id"] is None
        assert kwargs["school_scope"] is None
        return SimpleNamespace(published=SimpleNamespace(curriculum=SimpleNamespace(draft_revision=4)))

    def scalars(statement):
        params = list(statement.compile(dialect=postgresql.dialect()).params.values())
        assert learner in params and context in params and association in params
        return [check]

    monkeypatch.setattr(assigned_check, "resolve_associated_curriculum", resolve)
    monkeypatch.setattr(assigned_check, "scope_has_been_deleted", lambda *args: False)
    monkeypatch.setattr(assigned_check, "summarize_check", lambda session, found, revision: (found, revision))
    result = assigned_check.list_parent_checks(
        learner, context, association, SimpleNamespace(scalars=scalars),
        SimpleNamespace(account_id=account), "token",
    )
    assert result == [(check, 4)]


def test_mixed_parent_and_student_scope_is_rejected():
    with pytest.raises(assessment_context.CurriculumIntegrationError) as error:
        assessment_context.resolve_associated_curriculum(
            "token", uuid4(), uuid4(), uuid4(),
            parent_account_id=uuid4(), student_account_id=uuid4(),
        )
    assert error.value.status_code == 403
