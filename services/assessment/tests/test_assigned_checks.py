"""Targeted coverage of formative check scope, result selection and contracts."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.integrations import identity_profile
from app.integrations.curriculum_intelligence import PublishedCurriculumReference
from app.models.assigned_check import AssignedCheck
from app.schemas.assigned_check import AssignCheckRequest, CheckTarget
from app.services.assigned_check import select_check_targets, summarize_check, target_results


def target(alignment="direct"):
    return CheckTarget(
        objective_id=uuid4(), objective_title="Add fractions",
        skill_id=uuid4(), skill_code="MATH-004", alignment=alignment,
    )


def test_first_exact_verified_response_is_retained():
    direct, partial = target(), target("partial")
    results = target_results([direct, partial], [
        (uuid4(), direct.skill_id, True, False),
        (direct.objective_id, uuid4(), True, False),
        (direct.objective_id, direct.skill_id, False, True),
        (direct.objective_id, direct.skill_id, True, False),
    ])
    assert results[0].outcome == "incorrect"
    assert results[0].evidence_pending
    assert results[1].outcome == "unassessed"
    assert results[1].alignment == "partial"


def test_assignment_does_not_accept_client_score_or_targets():
    with pytest.raises(ValidationError):
        AssignCheckRequest(title="Check", curriculum_revision=2, correct=8)
    with pytest.raises(ValidationError):
        AssignCheckRequest(title=" ", curriculum_revision=2)


def test_direct_mapping_preferred_and_retired_mapping_excluded():
    curriculum_id, skill_id, retired_id = uuid4(), uuid4(), uuid4()
    objectives = [
        {"objective_id": uuid4(), "title": name, "description": name,
         "success_criteria": [name], "source_references": []}
        for name in ("Related fractions", "Direct fractions", "Retired")
    ]
    mappings = []
    for obj, skill, alignment, status in zip(
        objectives, [skill_id, skill_id, retired_id],
        ["partial", "direct", "direct"], ["active", "active", "retired"], strict=True,
    ):
        mappings.append({"objective_id": obj["objective_id"], "resolution_status": "mapped",
                         "mappings": [{"mapping_id": uuid4(), "skill_id": skill, "skill_code": "MATH-004",
                                       "skill_status": status, "alignment_type": alignment,
                                       "review_status": "approved"}]})
    published = PublishedCurriculumReference.model_validate({
        "curriculum": {"curriculum_id": curriculum_id, "draft_revision": 2, "status": "approved",
                       "subject": "Mathematics", "created_by_account_id": uuid4()},
        "structure": {"curriculum_id": curriculum_id, "draft_revision": 2,
                      "units": [{"topics": [{"objectives": objectives}]}]},
        "skill_mappings": {"curriculum_id": curriculum_id, "draft_revision": 2, "objectives": mappings},
    })
    targets = select_check_targets(published)
    assert len(targets) == 1
    assert targets[0].objective_id == objectives[1]["objective_id"]
    assert targets[0].alignment == "direct"


def test_summary_filters_by_scope_revision_verified_status_and_window():
    expected = target()
    assigned_at = datetime.now(UTC)
    check = AssignedCheck(
        check_id=uuid4(), learner_id=uuid4(), context_id=uuid4(),
        curriculum_association_id=uuid4(), curriculum_id=uuid4(), school_id=uuid4(),
        class_id=uuid4(), assigned_by_account_id=uuid4(), curriculum_revision=7,
        title="Check", targets=[expected.model_dump(mode="json")],
        assigned_at=assigned_at, closed_at=datetime.now(UTC),
    )

    def execute(statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        params = list(compiled.params.values())
        for column in ("learner_id", "context_id", "curriculum_association_id",
                       "curriculum_revision", "grading_status", "assistance_status",
                       "activity_type", "created_at", "submitted_at", "difficulty"):
            assert column in sql
        assert check.learner_id in params
        assert check.context_id in params
        assert check.curriculum_association_id in params
        assert check.curriculum_id in params
        assert 7 in params
        assert assigned_at in params
        assert check.closed_at in params
        return [(expected.objective_id, expected.skill_id, True, "submitted")]

    result = summarize_check(SimpleNamespace(execute=execute), check, 8)
    assert result.checked == result.correct == 1
    assert result.current_revision is False


def test_staff_context_mismatch_is_rejected(monkeypatch):
    learner, context, school, class_id = uuid4(), uuid4(), uuid4(), uuid4()
    scope = identity_profile.SchoolCheckScope(school, class_id, "teacher")

    def retrieve(token, settings, url):
        assert url.endswith(f"/classes/{class_id}/learners/{learner}/learning-context?role=teacher")
        return {"learner_id": learner, "context_id": context,
                "school_class_id": uuid4(), "status": "active"}

    monkeypatch.setattr(identity_profile, "_retrieve_authorized_resource", retrieve)
    with pytest.raises(identity_profile.LearnerContextNotFoundError):
        identity_profile.resolve_school_learner_context(
            "token", SimpleNamespace(base_url="http://identity"), learner, context, scope,
        )


def test_staff_access_denial_is_not_replaced_with_personal_access(monkeypatch):
    from app.integrations import assessment_context

    def denied(*args, **kwargs):
        raise identity_profile.LearnerContextAccessDeniedError()

    def forbidden(*args, **kwargs):
        pytest.fail("Staff authorization must not fall back to personal authorization")

    monkeypatch.setattr(assessment_context, "resolve_school_learner_context", denied)
    monkeypatch.setattr(assessment_context, "resolve_learner_context", forbidden)
    scope = identity_profile.SchoolCheckScope(uuid4(), uuid4(), "teacher")
    monkeypatch.setattr(assessment_context, "IdentityProfileSettings", lambda: object())
    with pytest.raises(assessment_context.CurriculumIntegrationError) as error:
        assessment_context.resolve_associated_curriculum(
            "token", uuid4(), uuid4(), uuid4(), school_scope=scope,
        )
    assert error.value.status_code == 403
