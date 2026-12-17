from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.dependencies import get_verified_learner
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import LearnerReference
from app.main import create_app
from app.models.learner_skill_state import LearnerSkillState


def test_learner_skill_retrieval(database_session):
    learner_id = uuid4()
    other_learner_id = uuid4()

    with database_session.begin():
        for owner, code in [
            (learner_id, "MATH-002"),
            (learner_id, "MATH-001"),
            (other_learner_id, "MATH-003"),
        ]:
            database_session.add(
                LearnerSkillState(
                    learner_id=owner,
                    skill_id=uuid4(),
                    skill_code=code,
                    total_evidence_count=1,
                    correct_evidence_count=1,
                    independent_evidence_count=1,
                    independent_correct_count=1,
                    eligible_opportunity_count=1,
                    current_correct_streak=1,
                    revision=1,
                )
            )

    def authorize_learner(learner_id):
        return LearnerReference(
            learner_id=learner_id,
            status="active",
        )

    application = create_app()
    application.dependency_overrides[get_database_session] = lambda: database_session

    # Fix the authorized identity for this retrieval test.
    application.dependency_overrides[get_verified_learner] = lambda: authorize_learner(learner_id)

    client = TestClient(application)
    url = f"/api/v1/learners/{learner_id}/skills"

    response = client.get(url)
    assert response.status_code == 200
    assert [state["skill_code"] for state in response.json()] == ["MATH-001", "MATH-002"]

    response = client.get(f"{url}/MATH-001")
    assert response.status_code == 200
    assert response.json()["eligible_opportunity_count"] == 1
    assert response.json()["criterion_attained_at"] is None

    response = client.get(f"{url}/MATH-003")
    assert response.status_code == 404


def test_learner_without_evidence(database_session):
    learner_id = uuid4()

    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    application.dependency_overrides[get_verified_learner] = lambda: LearnerReference(
        learner_id=learner_id,
        status="active",
    )

    client = TestClient(application)
    url = f"/api/v1/learners/{learner_id}/skills"

    response = client.get(url)

    assert response.status_code == 200
    assert response.json() == []

    response = client.get(f"{url}/MATH-001")

    assert response.status_code == 404
