from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.integrations.curriculum_intelligence import AssociatedCurriculum
from app.integrations.identity_profile import (
    ActiveAccount,
    VerifiedLearnerContext,
)
from app.schemas.learning_interaction import LearningInteractionRequest
from app.services.interaction_submission import (
    InteractionSubmissionError,
    prepare_verified_interaction,
)


@pytest.fixture
def interaction_payload():
    return {
        "assessment_attempt_id": str(uuid4()),
        "learner_id": str(uuid4()),
        "context_id": str(uuid4()),
        "curriculum_association_id": str(uuid4()),
        "curriculum_id": str(uuid4()),
        "curriculum_revision": 15,
        "objective_id": str(uuid4()),
        "item_id": str(uuid4()),
        "activity_type": "practice",
        "grading_verified": True,
        "is_correct": True,
        "assistance_status": "independent",
        "occurred_at": "2026-01-01T10:00:00Z",
        "skill_outcomes": [
            {
                "skill_id": str(uuid4()),
                "is_correct": True,
            }
        ],
    }


def test_verified_interaction_request(interaction_payload):
    result = LearningInteractionRequest.model_validate(interaction_payload)

    assert result.grading_verified is True
    assert len(result.skill_outcomes) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"grading_verified": False},
        {"curriculum_revision": -1},
        {"is_correct": "true"},
        {"occurred_at": "2026-01-01T10:00:00"},
        {"activity_type": "unsupported"},
        {"mastery_score": 1.0},
    ],
)
def test_invalid_interaction_request(interaction_payload, overrides):
    interaction_payload.update(overrides)

    with pytest.raises(ValidationError):
        LearningInteractionRequest.model_validate(interaction_payload)


def test_untrusted_mapping_type_rejected(interaction_payload):
    interaction_payload["skill_outcomes"][0]["alignment_type"] = "direct"

    with pytest.raises(ValidationError):
        LearningInteractionRequest.model_validate(interaction_payload)


def test_interaction_without_skill_outcomes(interaction_payload):
    interaction_payload["skill_outcomes"] = []

    result = LearningInteractionRequest.model_validate(interaction_payload)

    assert result.skill_outcomes == []


@pytest.fixture
def submission_dependencies(monkeypatch, interaction_payload):
    payload = interaction_payload

    context = VerifiedLearnerContext.model_validate(
        {
            "learner_id": payload["learner_id"],
            "context_id": payload["context_id"],
            "learner_status": "active",
            "context_status": "active",
        }
    )

    associated = AssociatedCurriculum.model_validate(
        {
            "learner_id": payload["learner_id"],
            "association": {
                "curriculum_association_id": (payload["curriculum_association_id"]),
                "curriculum_id": payload["curriculum_id"],
                "learning_context_id": payload["context_id"],
                "status": "active",
            },
            "published": {
                "curriculum": {
                    "curriculum_id": payload["curriculum_id"],
                    "draft_revision": 15,
                    "status": "approved",
                },
                "skill_mappings": {
                    "curriculum_id": payload["curriculum_id"],
                    "draft_revision": 15,
                    "objectives": [
                        {
                            "objective_id": payload["objective_id"],
                            "resolution_status": "mapped",
                            "mappings": [
                                {
                                    "mapping_id": str(uuid4()),
                                    "skill_id": (payload["skill_outcomes"][0]["skill_id"]),
                                    "skill_code": "MATH-001",
                                    "skill_status": "active",
                                    "alignment_type": "direct",
                                    "review_status": "approved",
                                }
                            ],
                        }
                    ],
                },
            },
        }
    )

    monkeypatch.setattr(
        "app.services.interaction_submission.resolve_active_account",
        lambda *args: ActiveAccount(
            account_id=uuid4(),
            status="active",
        ),
    )

    monkeypatch.setattr(
        "app.services.interaction_submission.resolve_learner_context",
        lambda *args: context,
    )

    monkeypatch.setattr(
        "app.services.interaction_submission.resolve_associated_curriculum",
        lambda *args: associated,
    )

    return context, associated


@pytest.mark.parametrize("alignment", ["direct", "partial", "unsupported"])
def test_prepare_verified_interaction(
    interaction_payload,
    submission_dependencies,
    alignment,
):
    _, associated = submission_dependencies
    objective = associated.published.skill_mappings.objectives[0]

    if alignment == "unsupported":
        objective.resolution_status = "unsupported"
        objective.mappings = []
    else:
        objective.mappings[0].alignment_type = alignment

    interaction_payload["is_correct"] = False

    request = LearningInteractionRequest.model_validate(interaction_payload)

    submission, attributions = prepare_verified_interaction(
        request,
        "test-user-token",
    )

    assert submission.is_correct is False

    if alignment == "unsupported":
        assert attributions == ()
    else:
        assert len(attributions) == 1
        assert attributions[0].alignment_type == alignment
        assert attributions[0].is_correct is True


@pytest.mark.parametrize(
    ("condition", "expected_status"),
    [
        ("revision", 409),
        ("objective", 422),
        ("association", 409),
        ("learner", 409),
        ("context", 409),
        ("duplicate_outcome", 422),
    ],
)
def test_reject_invalid_submission(
    interaction_payload,
    submission_dependencies,
    condition,
    expected_status,
):
    context, associated = submission_dependencies

    match condition:
        case "revision":
            interaction_payload["curriculum_revision"] = 14
        case "objective":
            interaction_payload["objective_id"] = str(uuid4())
        case "association":
            associated.association.status = "completed"
        case "learner":
            context.learner_status = "archived"
        case "context":
            context.context_status = "archived"
        case "duplicate_outcome":
            interaction_payload["skill_outcomes"].append(
                interaction_payload["skill_outcomes"][0].copy()
            )

    request = LearningInteractionRequest.model_validate(interaction_payload)

    with pytest.raises(InteractionSubmissionError) as error:
        prepare_verified_interaction(request, "test-user-token")

    assert error.value.status_code == expected_status
