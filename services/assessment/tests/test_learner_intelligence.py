from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import httpx2
import pytest
from pydantic import SecretStr

from app.core.config import EvidenceSubmissionSettings
from app.integrations.learner_intelligence import (
    EvidenceSubmissionError,
    LearningInteractionRequest,
    VerifiedSkillOutcome,
    submit_learning_interaction,
)
from app.models.assessment_attempt import AssistanceStatus
from app.models.assessment_presentation import ActivityType


@pytest.fixture
def submission():
    return LearningInteractionRequest(
        assessment_attempt_id=uuid4(),
        learner_id=uuid4(),
        context_id=uuid4(),
        curriculum_association_id=uuid4(),
        curriculum_id=uuid4(),
        curriculum_revision=15,
        objective_id=uuid4(),
        item_id=uuid4(),
        activity_type=ActivityType.PRACTICE,
        grading_verified=True,
        is_correct=True,
        assistance_status=AssistanceStatus.INDEPENDENT,
        occurred_at=datetime.now(UTC),
        skill_outcomes=(
            VerifiedSkillOutcome(
                skill_id=uuid4(),
                is_correct=True,
            ),
        ),
    )


@pytest.fixture
def settings():
    return EvidenceSubmissionSettings(
        client_secret=SecretStr("test-secret"),
    )


def token_response():
    return httpx2.Response(
        200,
        json={
            "access_token": "service-token",
            "token_type": "Bearer",
        },
    )


def test_verified_submission(monkeypatch, submission, settings):
    interaction_id = uuid4()

    upstream = Mock(
        side_effect=[
            token_response(),
            httpx2.Response(
                200,
                json={
                    "interaction_id": str(interaction_id),
                    "assessment_attempt_id": str(submission.assessment_attempt_id),
                    "recorded_at": datetime.now(UTC).isoformat(),
                    "attributed_skill_count": 1,
                },
            ),
        ],
    )

    monkeypatch.setattr(httpx2, "post", upstream)

    result = submit_learning_interaction(
        submission,
        "user-token",
        settings,
    )

    assert result.interaction_id == interaction_id

    token_call, evidence_call = upstream.call_args_list

    assert token_call.kwargs["data"]["client_id"] == "assessment-service"

    assert evidence_call.kwargs["headers"] == {
        "Authorization": "Bearer service-token",
        "X-Learner-Authorization": "Bearer user-token",
    }

    assert evidence_call.kwargs["json"] == submission.model_dump(mode="json")


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (401, "authorization_required", True),
        (403, "access_denied", False),
        (404, "scope_not_found", False),
        (409, "evidence_conflict", False),
        (422, "invalid_evidence", False),
        (503, "learner_intelligence_unavailable", True),
    ],
)
def test_submission_failure(
    monkeypatch,
    submission,
    settings,
    status,
    code,
    retryable,
):
    monkeypatch.setattr(
        httpx2,
        "post",
        Mock(
            side_effect=[
                token_response(),
                httpx2.Response(status),
            ],
        ),
    )

    with pytest.raises(EvidenceSubmissionError) as error:
        submit_learning_interaction(submission, "user-token", settings)

    assert error.value.code == code
    assert error.value.retryable == retryable


def test_service_unavailable(monkeypatch, submission, settings):
    monkeypatch.setattr(
        httpx2,
        "post",
        Mock(
            side_effect=[
                token_response(),
                httpx2.ConnectError("Service unavailable"),
            ],
        ),
    )

    with pytest.raises(EvidenceSubmissionError) as error:
        submit_learning_interaction(submission, "user-token", settings)

    assert error.value.retryable is True


def test_mismatched_acknowledgment(
    monkeypatch,
    submission,
    settings,
):
    monkeypatch.setattr(
        httpx2,
        "post",
        Mock(
            side_effect=[
                token_response(),
                httpx2.Response(
                    200,
                    json={
                        "interaction_id": str(uuid4()),
                        "assessment_attempt_id": str(uuid4()),
                        "recorded_at": datetime.now(UTC).isoformat(),
                        "attributed_skill_count": 1,
                    },
                ),
            ],
        ),
    )

    with pytest.raises(EvidenceSubmissionError) as error:
        submit_learning_interaction(submission, "user-token", settings)

    assert error.value.code == "inconsistent_evidence_acknowledgment"


def test_missing_credentials(monkeypatch, submission):
    upstream = Mock()
    monkeypatch.setattr(httpx2, "post", upstream)

    settings = EvidenceSubmissionSettings(client_secret=None)

    with pytest.raises(EvidenceSubmissionError) as error:
        submit_learning_interaction(submission, "user-token", settings)

    assert error.value.code == "service_credentials_unavailable"
    upstream.assert_not_called()
