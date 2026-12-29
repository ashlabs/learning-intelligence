"""Focused regression checks for adaptive practice and generation continuation."""

from unittest.mock import Mock, patch
from uuid import uuid4

import httpx2
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.integrations.learning_services import NO_MATCHING_QUESTION, call_service
from app.schemas.decision import (
    LearningObservation,
    LearningPace,
    LearningTarget,
    PaceProbabilities,
    PresentationOutcome,
    SkillState,
)
from app.services.decision_engine import build_candidates, permitted_difficulties


def observation(**kwargs):
    target = LearningTarget(
        objective_id=uuid4(),
        skill_id=uuid4(),
        skill_code="MATH-003",
        title="Integer addition and subtraction",
        alignment="direct",
    )
    return LearningObservation(
        curriculum_id=uuid4(),
        target=target,
        pace=kwargs.pop("pace", LearningPace(status="not_applicable")),
        **kwargs,
    )


def test_initial_practice_stays_on_selected_skill():
    for attained, expected in (
        (None, {"foundational", "standard"}),
        ("2026-12-22T00:00:00Z", {"standard", "advanced"}),
    ):
        current = observation(
            state=SkillState(
                revision=4,
                total_evidence_count=4,
                independent_evidence_count=4,
                independent_correct_count=3,
                current_correct_streak=1,
                criterion_attained_at=attained,
            ),
        )
        current.topic_targets = [current.target]

        candidates = build_candidates(current)
        assert {item.action for item in candidates} == {"practice"}
        assert {item.difficulty for item in candidates} == expected
        assert all(item.target == current.target for item in candidates)


def test_incorrect_response_cannot_increase_difficulty():
    current = observation(
        outcome=PresentationOutcome(
            presentation_id=uuid4(),
            status="active",
            difficulty="advanced",
            last_grading_status="verified",
            last_is_correct=False,
            incorrect_count=1,
        ),
    )

    candidates = build_candidates(current)
    assert {item.difficulty for item in candidates if item.action == "practice"} == {
        "standard",
        "advanced",
    }
    assert any(item.action == "tutoring" for item in candidates)

    current.outcome.pending_evidence_count = 1
    assert [item.action for item in build_candidates(current)] == [
        "synchronize_evidence"
    ]


def test_independent_success_and_prediction_bound_difficulty():
    current = observation(
        state=SkillState(
            revision=3,
            total_evidence_count=3,
            independent_evidence_count=3,
            independent_correct_count=2,
            current_correct_streak=2,
        ),
        outcome=PresentationOutcome(
            presentation_id=uuid4(),
            status="completed",
            difficulty="foundational",
            last_grading_status="verified",
            last_is_correct=True,
            last_assistance_status="independent",
        ),
        pace=LearningPace(
            status="available",
            state_revision=3,
            probabilities=PaceProbabilities(within_3=0.80, within_5=0.90),
        ),
    )
    assert permitted_difficulties(current) == ["standard", "foundational"]

    current.pace.probabilities = PaceProbabilities(within_3=0.20, within_5=0.40)
    assert permitted_difficulties(current) == ["foundational"]

    current.pace.probabilities = PaceProbabilities(within_3=0.80, within_5=0.90)
    current.outcome.last_assistance_status = "assisted"
    assert permitted_difficulties(current) == ["foundational"]
    assert build_candidates(current)[0].action == "reassessment"


def test_service_distinguishes_missing_inventory_and_accepts_generation_job():
    url = "http://assessment/api/v1/assessment-presentations"
    with patch("app.integrations.learning_services.httpx2.request") as request:
        request.return_value = httpx2.Response(
            409, json={"detail": NO_MATCHING_QUESTION}
        )
        try:
            call_service(url, "test-token", {})
        except HTTPException as error:
            assert error.status_code == 409
            assert error.detail == NO_MATCHING_QUESTION
        else:
            raise AssertionError("Expected inventory error")

        request.return_value = httpx2.Response(
            409, json={"detail": "Curriculum revision mismatch"}
        )
        try:
            call_service(url, "test-token", {})
        except HTTPException as error:
            assert error.detail != NO_MATCHING_QUESTION
        else:
            raise AssertionError("Expected scope error")

        request.return_value = httpx2.Response(202, json={"status": "pending"})
        assert call_service(url, "test-token", {}) == {"status": "pending"}


@pytest.mark.parametrize(
    ("mode", "activity_type"), [("manual_practice", "practice"), ("diagnostic", "diagnostic")]
)
def test_generation_and_continuation_preserve_selected_scope(mode, activity_type):
    current = observation()
    learner_id, context_id, association_id, job_id = (uuid4() for _ in range(4))
    prefix = (
        f"/api/v1/learners/{learner_id}/contexts/{context_id}"
        f"/curriculum-associations/{association_id}"
    )
    job = {
        "job_id": str(job_id),
        "curriculum_id": str(current.curriculum_id),
        "curriculum_revision": 15,
        "objective_id": str(current.target.objective_id),
        "skill_id": str(current.target.skill_id),
        "difficulty": "standard",
        "status": "pending",
        "result_item_id": None,
    }
    associated = {
        "learner_id": str(learner_id),
        "association": {
            "curriculum_association_id": str(association_id),
            "learning_context_id": str(context_id),
            "status": "active",
            "curriculum_id": str(current.curriculum_id),
        },
        "published": {
            "curriculum": {
                "curriculum_id": str(current.curriculum_id),
                "status": "approved",
                "draft_revision": 15,
            },
        },
    }

    application = main.create_app()
    application.dependency_overrides[main.get_active_account] = lambda: Mock()
    application.dependency_overrides[main.get_user_access_token] = lambda: "test-token"

    request = {
        "request_id": str(uuid4()),
        "curriculum_revision": 15,
        "objective_id": job["objective_id"],
        "skill_id": job["skill_id"],
        "mode": mode,
        "requested_difficulty": "standard",
    }
    continuation = {
        "curriculum_revision": 15,
        "objective_id": job["objective_id"],
        "skill_id": job["skill_id"],
        "difficulty": "standard",
        "activity_type": activity_type,
    }

    with (
        TestClient(application) as client,
        patch.object(main, "authorize_participation"),
        patch.object(main, "observe_learning", return_value=current),
        patch.object(main, "call_service") as service,
    ):
        # A genuine inventory miss starts exactly one generation job.
        service.side_effect = [HTTPException(409, NO_MATCHING_QUESTION), job]
        result = client.post(prefix + "/next-activity", json=request)
        assert result.status_code == 200
        assert result.json()["execution_status"] == "generation_pending"
        assert result.json()["generation_job_id"] == str(job_id)
        assert service.call_args_list[0].args[2]["activity_type"] == activity_type
        assert service.call_args_list[0].args[2]["allow_repeat"] is False
        if mode == "diagnostic":
            assert result.json()["decision"]["selected"]["action"] == "diagnostic"
            assert result.json()["decision"]["prediction_used"] is False
        assert service.call_args_list[1].args[2]["difficulty"] == "standard"

        # A scope conflict does not start a generation job.
        service.reset_mock()
        service.side_effect = [
            HTTPException(409, "Learning service rejected the request")
        ]
        result = client.post(prefix + "/next-activity", json=request)
        assert result.json()["execution_status"] == "unavailable"
        assert service.call_count == 1

        # Pending jobs never cause a presentation.
        service.reset_mock()
        service.side_effect = [job]
        result = client.post(
            prefix + f"/generated-activity/{job_id}", json=continuation
        )
        assert result.json()["execution_status"] == "generation_pending"
        assert service.call_count == 1

        # Failed generation and a mismatched continuation cannot present an item.
        service.reset_mock()
        service.side_effect = [{**job, "status": "failed"}]
        result = client.post(
            prefix + f"/generated-activity/{job_id}", json=continuation
        )
        assert result.json()["execution_status"] == "unavailable"
        assert service.call_count == 1

        service.reset_mock()
        service.side_effect = [job]
        result = client.post(
            prefix + f"/generated-activity/{job_id}",
            json={**continuation, "difficulty": "advanced"},
        )
        assert result.status_code == 409
        assert service.call_count == 1

        # Completed jobs only present unseen questions from the selected scope.
        service.reset_mock()
        service.side_effect = [
            {**job, "status": "succeeded", "result_item_id": str(uuid4())},
            associated,
            {"presentation_id": str(uuid4())},
        ]
        result = client.post(
            prefix + f"/generated-activity/{job_id}", json=continuation
        )
        assert result.status_code == 200
        assert result.json()["execution_status"] == "completed"
        assert result.json()["presentation"] is not None
        assert service.call_args.args[2] == {
            **continuation,
            "allow_repeat": False,
        }


def test_exhausted_advanced_generation_uses_one_permitted_standard_fallback():
    current = observation(
        state=SkillState(
            revision=3,
            total_evidence_count=3,
            independent_evidence_count=3,
            independent_correct_count=2,
            current_correct_streak=2,
        ),
        outcome=PresentationOutcome(
            presentation_id=uuid4(),
            status="completed",
            difficulty="standard",
            last_grading_status="verified",
            last_is_correct=True,
            last_assistance_status="independent",
        ),
        pace=LearningPace(
            status="available",
            state_revision=3,
            probabilities=PaceProbabilities(within_3=0.78, within_5=0.85),
        ),
    )
    job = main.GenerationJobReference(
        job_id=uuid4(),
        curriculum_id=current.curriculum_id,
        curriculum_revision=15,
        objective_id=current.target.objective_id,
        skill_id=current.target.skill_id,
        difficulty="advanced",
        status="failed",
        error_code="attempts_exhausted",
    )
    request = main.GenerationContinuationRequest(
        curriculum_revision=15,
        objective_id=job.objective_id,
        skill_id=job.skill_id,
        difficulty="advanced",
        activity_type="practice",
        allow_standard_fallback=True,
        previous_presentation_id=current.outcome.presentation_id,
    )
    standard_job = job.model_copy(
        update={
            "job_id": uuid4(),
            "difficulty": "standard",
            "status": "pending",
            "error_code": None,
        }
    )
    scope = (uuid4(), uuid4(), uuid4(), "test-token", main.OrchestrationSettings())

    with (
        patch.object(main, "observe_learning", return_value=current),
        patch.object(main, "call_service") as service,
    ):
        # Reuse an unseen standard question if it already exists.
        service.return_value = {
            "presentation_id": str(uuid4()),
            "difficulty": "standard",
        }
        result = main.standard_practice_fallback(job, request, *scope)
        assert result["execution_status"] == "completed"
        assert result["fallback"]["to_difficulty"] == "standard"
        assert service.call_count == 1
        assert service.call_args.args[2]["allow_repeat"] is False

        # Otherwise, schedule exactly one standard generation job.
        service.reset_mock()
        service.side_effect = [
            HTTPException(409, NO_MATCHING_QUESTION),
            standard_job.model_dump(mode="json"),
        ]
        result = main.standard_practice_fallback(job, request, *scope)
        assert result["execution_status"] == "generation_pending"
        assert result["fallback"]["generation_job_id"] == standard_job.job_id
        assert service.call_args_list[1].args[2]["difficulty"] == "standard"
        assert service.call_count == 2

        # A standard-generation failure cannot start a third activity.
        service.reset_mock()
        failed_standard = standard_job.model_copy(
            update={"status": "failed", "error_code": "attempts_exhausted"}
        )
        assert main.standard_practice_fallback(failed_standard, request, *scope) is None
        service.assert_not_called()

        # Recheck the policy; pending evidence cannot be bypassed by fallback.
        current.outcome.pending_evidence_count = 1
        assert main.standard_practice_fallback(job, request, *scope) is None
        service.assert_not_called()
