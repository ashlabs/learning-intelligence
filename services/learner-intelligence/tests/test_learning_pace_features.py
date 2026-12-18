from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.models.learning_interaction import AssistanceStatus
from app.services.learning_pace import derive_prediction_features
from app.services.skill_progress import (
    EvidenceObservation,
    calculate_skill_progress,
    calculate_skill_progress_details,
)


def observation(
    index,
    item,
    correct=True,
    assistance=AssistanceStatus.INDEPENDENT,
):
    return EvidenceObservation(
        interaction_id=UUID(int=100 + index),
        item_id=UUID(int=item),
        occurred_at=(datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=index)),
        is_correct=correct,
        assistance_status=assistance,
    )


def test_eligible_accuracy_excludes_repeated_items():
    evidence = [
        observation(1, 1),
        observation(2, 1),
        observation(3, 2, correct=False),
        observation(4, 3),
    ]

    details = calculate_skill_progress_details(evidence)

    features, reason = derive_prediction_features("MATH-001", details)

    assert reason is None
    assert details.progress.independent_correct_count == 3
    assert details.eligible_correct_count == 2
    assert features.eligible_opportunities == 3
    assert features.eligible_accuracy == pytest.approx(2 / 3)
    assert features.eligible_fraction == pytest.approx(3 / 4)
    assert features.current_streak == 1

    assert calculate_skill_progress(evidence) == details.progress


@pytest.mark.parametrize(
    "latest",
    [
        observation(4, 3),
        observation(4, 4, assistance=AssistanceStatus.ASSISTED),
    ],
)
def test_ineligible_latest_evidence(latest):
    details = calculate_skill_progress_details(
        [
            observation(1, 1),
            observation(2, 2, correct=False),
            observation(3, 3),
            latest,
        ]
    )

    assert derive_prediction_features("MATH-001", details) == (
        None,
        "latest_evidence_ineligible",
    )


def test_insufficient_eligible_evidence():
    details = calculate_skill_progress_details([observation(1, 1), observation(2, 2)])

    assert derive_prediction_features("MATH-001", details) == (
        None,
        "insufficient_eligible_opportunities",
    )


def test_first_attainment_is_preserved():
    details = calculate_skill_progress_details(
        [
            observation(1, 1),
            observation(2, 2),
            observation(3, 3),
            observation(4, 4, correct=False),
        ]
    )

    assert details.progress.current_correct_streak == 0

    assert derive_prediction_features("MATH-001", details) == (
        None,
        "criterion_already_attained",
    )


def test_empty_evidence():
    details = calculate_skill_progress_details([])

    assert derive_prediction_features("MATH-001", details) == (
        None,
        "no_evidence",
    )
