from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.dependencies import get_verified_learner
from app.core.security import (
    AuthenticatedIdentity,
    get_authenticated_assessment_service,
    get_delegated_user_token,
)
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import LearnerReference
from app.main import create_app
from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import (
    ActivityType,
    AssistanceStatus,
    LearningInteraction,
)
from app.models.outbox_event import OutboxEvent
from app.models.skill_evidence import AlignmentType
from app.schemas.deletion_event import DeletionRequestEvent
from app.schemas.learning_interaction import LearningInteractionRequest
from app.services.data_deletion import process_deletion_request
from app.services.learner_skill_state import lock_learner, rebuild_skill_state
from app.services.learning_interaction import (
    InteractionConflictError,
    InteractionDeletionError,
    SkillAttribution,
    VerifiedInteraction,
    record_verified_interaction,
)
from app.services.learning_pace import load_prediction_snapshot


@pytest.fixture
def submission():
    return VerifiedInteraction(
        assessment_attempt_id=uuid4(),
        learner_id=uuid4(),
        context_id=uuid4(),
        curriculum_association_id=uuid4(),
        curriculum_id=uuid4(),
        curriculum_revision=15,
        objective_id=uuid4(),
        item_id=uuid4(),
        activity_type=ActivityType.PRACTICE,
        is_correct=True,
        assistance_status=AssistanceStatus.INDEPENDENT,
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


@pytest.fixture
def attribution():
    return SkillAttribution(
        skill_id=uuid4(),
        skill_code="MATH-001",
        mapping_id=uuid4(),
        alignment_type=AlignmentType.DIRECT,
        is_correct=True,
    )


def next_submission(submission, minutes):
    return replace(
        submission,
        assessment_attempt_id=uuid4(),
        item_id=uuid4(),
        occurred_at=submission.occurred_at + timedelta(minutes=minutes),
    )


def get_state(session, learner_id):
    return session.scalar(
        select(LearnerSkillState).where(LearnerSkillState.learner_id == learner_id)
    )


def test_record_interaction_updates_state(database_session, submission, attribution):
    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

        for minutes in (1, 2):
            record_verified_interaction(
                database_session,
                next_submission(submission, minutes),
                [attribution],
            )

        state = get_state(database_session, submission.learner_id)

        assert state.total_evidence_count == 3
        assert state.current_correct_streak == 3
        assert state.criterion_attained_opportunity == 3
        assert state.revision == 3


def test_duplicate_interaction_is_idempotent(database_session, submission, attribution):
    with database_session.begin():
        first = record_verified_interaction(database_session, submission, [attribution])
        second = record_verified_interaction(database_session, submission, [attribution])

        assert first.interaction_id == second.interaction_id

        state = get_state(database_session, submission.learner_id)
        assert state.total_evidence_count == 1
        assert state.revision == 1


def test_conflicting_attempt_is_rejected(database_session, submission, attribution):
    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

        with pytest.raises(InteractionConflictError):
            record_verified_interaction(
                database_session,
                replace(submission, is_correct=False),
                [attribution],
            )

        assert get_state(database_session, submission.learner_id).total_evidence_count == 1


def test_interaction_without_skill_evidence_is_retained(database_session, submission):
    with database_session.begin():
        interaction = record_verified_interaction(database_session, submission, [])

        assert interaction.interaction_id is not None
        assert get_state(database_session, submission.learner_id) is None


def test_out_of_order_submission(database_session, submission, attribution):
    with database_session.begin():
        latest = next_submission(submission, 2)

        for attempt in (
            latest,
            submission,
            next_submission(submission, 1),
        ):
            record_verified_interaction(database_session, attempt, [attribution])

        state = get_state(database_session, submission.learner_id)

        assert state.total_evidence_count == 3
        assert state.criterion_attained_at == latest.occurred_at


def test_reconstruction_after_evidence_deletion(database_session, submission, attribution):
    with database_session.begin():
        interaction = record_verified_interaction(database_session, submission, [attribution])

        record_verified_interaction(
            database_session,
            next_submission(submission, 1),
            [attribution],
        )

        database_session.delete(interaction)

        lock_learner(database_session, submission.learner_id)

        state = rebuild_skill_state(
            database_session,
            submission.learner_id,
            attribution.skill_id,
            attribution.skill_code,
        )

        assert state.total_evidence_count == 1
        assert state.current_correct_streak == 1
        assert state.revision == 3


def test_failed_state_update_rolls_back_interaction(database_session, submission, attribution):
    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

    with (
        pytest.raises(ValueError, match="Canonical skill identity mismatch"),
        database_session.begin(),
    ):
        record_verified_interaction(
            database_session,
            next_submission(submission, 1),
            [replace(attribution, skill_id=uuid4())],
        )

    with database_session.begin():
        count = database_session.scalar(
            select(func.count())
            .select_from(LearningInteraction)
            .where(LearningInteraction.learner_id == submission.learner_id)
        )

        assert count == 1
        assert get_state(database_session, submission.learner_id).total_evidence_count == 1


def test_skill_evidence_history(
    database_session,
    submission,
    attribution,
):
    latest = replace(
        next_submission(submission, 1),
        objective_id=uuid4(),
        is_correct=False,
    )

    partial = replace(
        attribution,
        mapping_id=uuid4(),
        alignment_type=AlignmentType.PARTIAL,
    )

    unrelated = replace(
        next_submission(submission, 2),
        learner_id=uuid4(),
    )

    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])
        record_verified_interaction(database_session, latest, [partial])
        record_verified_interaction(database_session, unrelated, [attribution])

    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    application.dependency_overrides[get_verified_learner] = lambda: LearnerReference(
        learner_id=submission.learner_id,
        status="active",
    )

    client = TestClient(application)

    url = f"/api/v1/learners/{submission.learner_id}/skills/MATH-001/evidence"

    response = client.get(url, params={"limit": 1})
    assert response.status_code == 200

    page = response.json()
    assert page["has_more"] is True
    assert len(page["items"]) == 1

    evidence = page["items"][0]
    assert evidence["assessment_attempt_id"] == str(latest.assessment_attempt_id)
    assert evidence["alignment_type"] == "partial"
    assert evidence["skill_is_correct"] is True
    assert evidence["interaction_is_correct"] is False

    response = client.get(
        url,
        params={"limit": 1, "offset": 1},
    )

    assert response.status_code == 200

    page = response.json()
    assert page["has_more"] is False
    assert len(page["items"]) == 1
    assert page["items"][0]["alignment_type"] == "direct"

    response = client.get(
        url,
        params={"limit": 1, "offset": 2},
    )

    assert response.json()["items"] == []

    assert client.get(url, params={"limit": 101}).status_code == 422
    assert client.get(url, params={"offset": -1}).status_code == 422


def test_interaction_submission_api(
    database_session,
    submission,
    attribution,
    monkeypatch,
):
    application = create_app()

    application.dependency_overrides[get_database_session] = lambda: database_session

    application.dependency_overrides[get_authenticated_assessment_service] = lambda: (
        AuthenticatedIdentity(
            subject="test-assessment-service",
            issuer="test-issuer",
        )
    )

    application.dependency_overrides[get_delegated_user_token] = lambda: "test-user-token"

    def prepare(request, user_token):
        assert user_token == "test-user-token"

        verified = VerifiedInteraction(
            **request.model_dump(exclude={"grading_verified", "skill_outcomes"})
        )

        return verified, (attribution,)

    monkeypatch.setattr(
        "app.api.learning_interaction.prepare_verified_interaction",
        prepare,
    )

    payload = LearningInteractionRequest.model_validate(
        {
            **asdict(submission),
            "grading_verified": True,
            "skill_outcomes": [
                {
                    "skill_id": attribution.skill_id,
                    "is_correct": attribution.is_correct,
                }
            ],
        }
    ).model_dump(mode="json")

    client = TestClient(application)
    url = "/api/v1/internal/learning-interactions"

    response = client.post(url, json=payload)
    assert response.status_code == 200

    first = response.json()
    assert first["attributed_skill_count"] == 1

    response = client.post(url, json=payload)
    assert response.status_code == 200
    assert response.json() == first

    conflicting = {**payload, "is_correct": False}

    response = client.post(url, json=conflicting)
    assert response.status_code == 409

    state = get_state(database_session, submission.learner_id)
    assert state.total_evidence_count == 1
    assert state.current_correct_streak == 1
    assert state.revision == 1


def get_learner_outbox_events(session, learner_id):
    events = session.scalars(select(OutboxEvent)).all()

    return [event for event in events if event.payload["data"]["learner_id"] == str(learner_id)]


def test_outbox_events_are_idempotent(
    database_session,
    submission,
    attribution,
):
    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

        record_verified_interaction(database_session, submission, [attribution])

        record_verified_interaction(
            database_session,
            next_submission(submission, 1),
            [attribution],
        )

    with database_session.begin():
        state = get_state(database_session, submission.learner_id)

        events = get_learner_outbox_events(database_session, submission.learner_id)

        assert len(events) == 2

        assert sorted(event.payload["data"]["revision"] for event in events) == [1, 2]

        for event in events:
            assert event.event_type == "LearnerSkillStateUpdated"
            assert event.payload["source"] == "learner-intelligence"
            assert event.payload["schema_version"] == 1
            assert event.payload["data"]["state_id"] == str(state.state_id)
            assert event.published_at is None
            assert event.retry_count == 0


def test_interaction_rollback_removes_outbox_event(
    database_session,
    submission,
    attribution,
):
    with (
        pytest.raises(RuntimeError, match="Simulated failure"),
        database_session.begin(),
    ):
        record_verified_interaction(database_session, submission, [attribution])

        raise RuntimeError("Simulated failure")

    with database_session.begin():
        assert get_state(database_session, submission.learner_id) is None

        assert get_learner_outbox_events(database_session, submission.learner_id) == []

        count = database_session.scalar(
            select(func.count())
            .select_from(LearningInteraction)
            .where(LearningInteraction.learner_id == submission.learner_id)
        )

        assert count == 0


def deletion_request(learner_id, context_id=None):
    return DeletionRequestEvent.model_validate(
        {
            "event_id": uuid4(),
            "event_type": (
                "LearningContextDeletionRequested" if context_id else "LearnerDeletionRequested"
            ),
            "schema_version": 1,
            "source": "identity-profile",
            "occurred_at": datetime.now(UTC),
            "data": {
                "learner_id": learner_id,
                "context_id": context_id,
            },
        }
    )


def test_context_deletion_reconstructs_skill_state(
    database_session,
    submission,
    attribution,
):
    surviving = replace(
        next_submission(submission, 2),
        context_id=uuid4(),
        curriculum_association_id=uuid4(),
    )

    with database_session.begin():
        for attempt in (
            submission,
            next_submission(submission, 1),
            surviving,
        ):
            record_verified_interaction(database_session, attempt, [attribution])

    event = deletion_request(
        submission.learner_id,
        submission.context_id,
    )

    with database_session.begin():
        assert process_deletion_request(database_session, event)
        assert not process_deletion_request(database_session, event)

    with database_session.begin():
        state = get_state(database_session, submission.learner_id)

        assert state.total_evidence_count == 1
        assert state.current_correct_streak == 1
        assert state.criterion_attained_at is None

        events = get_learner_outbox_events(database_session, submission.learner_id)

        completions = [
            event for event in events if event.event_type == "LearningContextDataDeletionCompleted"
        ]

        assert len(completions) == 1

    with (
        pytest.raises(InteractionDeletionError),
        database_session.begin(),
    ):
        record_verified_interaction(database_session, submission, [attribution])


def test_learner_deletion_removes_owned_data(
    database_session,
    submission,
    attribution,
):
    other = replace(
        submission,
        learner_id=uuid4(),
        assessment_attempt_id=uuid4(),
    )

    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

        record_verified_interaction(database_session, other, [attribution])

    event = deletion_request(submission.learner_id)

    with database_session.begin():
        assert process_deletion_request(database_session, event)
        assert not process_deletion_request(database_session, event)

    with database_session.begin():
        assert get_state(database_session, submission.learner_id) is None

        assert get_state(database_session, other.learner_id).total_evidence_count == 1

        count = database_session.scalar(
            select(func.count())
            .select_from(LearningInteraction)
            .where(LearningInteraction.learner_id == submission.learner_id)
        )

        assert count == 0

        completions = [
            event
            for event in get_learner_outbox_events(database_session, submission.learner_id)
            if event.event_type == "LearnerDataDeletionCompleted"
        ]

        assert len(completions) == 1

    with (
        pytest.raises(InteractionDeletionError),
        database_session.begin(),
    ):
        record_verified_interaction(database_session, submission, [attribution])


def test_deletion_rollback(
    database_session,
    submission,
    attribution,
):
    with database_session.begin():
        record_verified_interaction(database_session, submission, [attribution])

    event = deletion_request(submission.learner_id)

    with (
        pytest.raises(RuntimeError, match="Simulated failure"),
        database_session.begin(),
    ):
        process_deletion_request(database_session, event)
        raise RuntimeError("Simulated failure")

    with database_session.begin():
        state = get_state(database_session, submission.learner_id)

        assert state.total_evidence_count == 1

        events = get_learner_outbox_events(database_session, submission.learner_id)

        assert len(events) == 1
        assert events[0].event_type == "LearnerSkillStateUpdated"

    with database_session.begin():
        assert process_deletion_request(database_session, event)


def test_prediction_snapshot(database_session, submission, attribution):
    first_item = uuid4()

    observations = [
        (first_item, True),
        (first_item, True),
        (uuid4(), False),
        (uuid4(), True),
    ]

    with database_session.begin():
        for index, (item_id, correct) in enumerate(observations):
            current = replace(
                submission,
                assessment_attempt_id=uuid4(),
                item_id=item_id,
                is_correct=correct,
                occurred_at=submission.occurred_at + timedelta(seconds=index),
            )

            record_verified_interaction(
                database_session,
                current,
                [replace(attribution, is_correct=correct)],
            )

    snapshot = load_prediction_snapshot(
        database_session,
        submission.learner_id,
        attribution.skill_code,
    )

    assert snapshot.reason is None
    assert snapshot.state_id is not None
    assert snapshot.state_revision == 4
    assert snapshot.features.eligible_opportunities == 3
    assert snapshot.features.eligible_accuracy == pytest.approx(2 / 3)
    assert snapshot.features.eligible_fraction == pytest.approx(3 / 4)
