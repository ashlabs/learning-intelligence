from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import (
    ActivityType,
    AssistanceStatus,
    LearningInteraction,
)
from app.models.skill_evidence import AlignmentType
from app.services.learner_skill_state import lock_learner, rebuild_skill_state
from app.services.learning_interaction import (
    InteractionConflictError,
    SkillAttribution,
    VerifiedInteraction,
    record_verified_interaction,
)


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
