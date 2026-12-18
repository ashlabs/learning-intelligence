from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import get_verified_learner_context
from app.database.dependencies import get_database_session
from app.integrations.curriculum_intelligence import AssociatedCurriculum
from app.integrations.identity_profile import VerifiedLearnerContext
from app.main import create_app
from app.models.learner_skill_state import LearnerSkillState


def test_curriculum_progress_projection(database_session, monkeypatch):
    learner_id = uuid4()
    context_id = uuid4()
    association_id = uuid4()
    curriculum_id = uuid4()
    skill_id = uuid4()

    def objective(resolution, mappings):
        return {
            "objective_id": str(uuid4()),
            "resolution_status": resolution,
            "mappings": mappings,
        }

    def mapping(alignment):
        return {
            "mapping_id": str(uuid4()),
            "skill_id": str(skill_id),
            "skill_code": "MATH-001",
            "alignment_type": alignment,
            "review_status": "approved",
            "skill_status": "active",
        }

    associated = AssociatedCurriculum.model_validate(
        {
            "learner_id": str(learner_id),
            "association": {
                "curriculum_association_id": str(association_id),
                "curriculum_id": str(curriculum_id),
                "learning_context_id": str(context_id),
                "status": "active",
            },
            "published": {
                "curriculum": {
                    "curriculum_id": str(curriculum_id),
                    "draft_revision": 15,
                    "status": "approved",
                },
                "skill_mappings": {
                    "curriculum_id": str(curriculum_id),
                    "draft_revision": 15,
                    "objectives": [
                        objective("mapped", [mapping("direct")]),
                        objective("mapped", [mapping("partial")]),
                        objective("unsupported", []),
                    ],
                },
            },
        }
    )

    with database_session.begin():
        database_session.add(
            LearnerSkillState(
                learner_id=learner_id,
                skill_id=skill_id,
                skill_code="MATH-001",
                total_evidence_count=3,
                correct_evidence_count=3,
                independent_evidence_count=3,
                independent_correct_count=3,
                eligible_opportunity_count=3,
                current_correct_streak=3,
                criterion_attained_at=datetime(2026, 1, 1, tzinfo=UTC),
                criterion_attained_opportunity=3,
                revision=1,
            )
        )

    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    application.dependency_overrides[get_verified_learner_context] = lambda: VerifiedLearnerContext(
        learner_id=learner_id,
        context_id=context_id,
        learner_status="active",
        context_status="active",
    )

    monkeypatch.setattr(
        "app.api.curriculum_progress.resolve_associated_curriculum",
        lambda *args, **kwargs: associated,
    )

    client = TestClient(application)

    url = f"/api/v1/learners/{learner_id}/curriculum-associations/{association_id}/progress"

    response = client.get(
        url,
        params={"context_id": str(context_id)},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200

    result = response.json()
    assert result["curriculum_revision"] == 15

    direct, partial, unsupported = result["objectives"]

    assert direct["coverage_status"] == "direct"
    assert direct["partial_skill_progress"] == []

    state = direct["direct_skill_progress"][0]["state"]
    assert state["criterion_attained_opportunity"] == 3

    assert partial["coverage_status"] == "partial"
    assert partial["direct_skill_progress"] == []
    assert partial["partial_skill_progress"][0]["state"] == state

    assert unsupported["coverage_status"] == "unavailable"
    assert unsupported["direct_skill_progress"] == []
    assert unsupported["partial_skill_progress"] == []

    # Reject inconsistent canonical skill identities.
    associated.published.skill_mappings.objectives[0].mappings[0].skill_id = uuid4()

    response = client.get(
        url,
        params={"context_id": str(context_id)},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 503
