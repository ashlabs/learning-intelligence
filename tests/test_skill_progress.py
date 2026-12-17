from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.models.learning_interaction import AssistanceStatus
from app.services.skill_progress import (
    EvidenceObservation,
    calculate_skill_progress,
)


BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def observation(
    number: int,
    *,
    correct: bool = True,
    assistance: AssistanceStatus = AssistanceStatus.INDEPENDENT,
    item_number: int | None = None,
) -> EvidenceObservation:
    return EvidenceObservation(
        interaction_id=UUID(int=number),
        item_id=UUID(int=item_number if item_number is not None else number),
        occurred_at=BASE_TIME + timedelta(minutes=number),
        is_correct=correct,
        assistance_status=assistance,
    )


def test_empty_history():
    progress = calculate_skill_progress([])

    assert progress.total_evidence_count == 0
    assert progress.current_correct_streak == 0
    assert progress.criterion_attained_at is None
    assert progress.last_evidence_at is None


def test_criterion_attainment():
    progress = calculate_skill_progress(
        [observation(1), observation(2), observation(3)]
    )

    assert progress.eligible_opportunity_count == 3
    assert progress.current_correct_streak == 3
    assert progress.criterion_attained_opportunity == 3
    assert progress.criterion_attained_at == observation(3).occurred_at


def test_incorrect_response_resets_streak():
    progress = calculate_skill_progress(
        [
            observation(1),
            observation(2),
            observation(3, correct=False),
            observation(4),
            observation(5),
        ]
    )

    assert progress.correct_evidence_count == 4
    assert progress.eligible_opportunity_count == 5
    assert progress.current_correct_streak == 2
    assert progress.criterion_attained_at is None


@pytest.mark.parametrize(
    "assistance",
    [AssistanceStatus.ASSISTED, AssistanceStatus.UNKNOWN],
)
def test_ineligible_response_resets_streak(assistance):
    progress = calculate_skill_progress(
        [
            observation(1),
            observation(2),
            observation(3, assistance=assistance),
            observation(4),
            observation(5),
            observation(6),
        ]
    )

    assert progress.total_evidence_count == 6
    assert progress.correct_evidence_count == 6
    assert progress.independent_evidence_count == 5
    assert progress.eligible_opportunity_count == 5
    assert progress.criterion_attained_opportunity == 5
    assert progress.criterion_attained_at == observation(6).occurred_at


def test_repeated_item_resets_streak():
    progress = calculate_skill_progress(
        [
            observation(1),
            observation(2),
            observation(3, item_number=1),
            observation(4),
        ]
    )

    assert progress.independent_evidence_count == 4
    assert progress.eligible_opportunity_count == 3
    assert progress.current_correct_streak == 1
    assert progress.criterion_attained_at is None


def test_assisted_first_attempt_does_not_make_repeat_eligible():
    progress = calculate_skill_progress(
        [
            observation(1, assistance=AssistanceStatus.ASSISTED),
            observation(2, item_number=1),
        ]
    )

    assert progress.independent_evidence_count == 1
    assert progress.eligible_opportunity_count == 0


def test_historical_attainment_is_preserved():
    progress = calculate_skill_progress(
        [
            observation(1),
            observation(2),
            observation(3),
            observation(4, correct=False),
        ]
    )

    assert progress.current_correct_streak == 0
    assert progress.criterion_attained_opportunity == 3
    assert progress.criterion_attained_at == observation(3).occurred_at


def test_out_of_order_evidence_is_reconstructed():
    observations = [
        observation(1),
        observation(2),
        observation(3),
        observation(4, correct=False),
    ]

    assert calculate_skill_progress(observations) == (
        calculate_skill_progress(reversed(observations))
    )