"""Deterministic learner-skill progress calculation."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.models.learning_interaction import AssistanceStatus

CRITERION_STREAK = 3


@dataclass(frozen=True, slots=True)
class EvidenceObservation:
    """One verified observation for a canonical skill."""

    interaction_id: UUID
    item_id: UUID
    occurred_at: datetime
    is_correct: bool
    assistance_status: AssistanceStatus


@dataclass(frozen=True, slots=True)
class SkillProgress:
    """Derived progress from chronological skill evidence."""

    total_evidence_count: int
    correct_evidence_count: int
    independent_evidence_count: int
    independent_correct_count: int
    eligible_opportunity_count: int
    current_correct_streak: int
    criterion_attained_at: datetime | None
    criterion_attained_opportunity: int | None
    last_evidence_at: datetime | None


@dataclass(frozen=True, slots=True)
class SkillProgressDetails:
    """Derived progress and additional prediction-specific evidence."""

    progress: SkillProgress
    eligible_correct_count: int
    latest_evidence_eligible: bool


def calculate_skill_progress_details(
    observations: Iterable[EvidenceObservation],
) -> SkillProgress:
    """Reconstruct progress for one learner and canonical skill."""
    ordered = sorted(
        observations,
        key=lambda observation: (
            observation.occurred_at,
            observation.interaction_id,
        ),
    )

    correct_count = 0
    independent_count = 0
    independent_correct_count = 0
    eligible_count = 0
    streak = 0
    eligible_correct_count = 0
    latest_evidence_eligible = False
    attained_at = None
    attained_opportunity = None
    seen_items: set[UUID] = set()

    for observation in ordered:
        if observation.is_correct:
            correct_count += 1

        independent = observation.assistance_status == AssistanceStatus.INDEPENDENT

        if independent:
            independent_count += 1

            if observation.is_correct:
                independent_correct_count += 1

        repeated_item = observation.item_id in seen_items
        seen_items.add(observation.item_id)

        eligible = independent and not repeated_item
        latest_evidence_eligible = eligible

        if not eligible:
            streak = 0
            continue

        eligible_count += 1

        if observation.is_correct:
            eligible_correct_count += 1
            streak += 1
        else:
            streak = 0

        if streak >= CRITERION_STREAK and attained_at is None:
            attained_at = observation.occurred_at
            attained_opportunity = eligible_count

    return SkillProgressDetails(
        progress=SkillProgress(
            total_evidence_count=len(ordered),
            correct_evidence_count=correct_count,
            independent_evidence_count=independent_count,
            independent_correct_count=independent_correct_count,
            eligible_opportunity_count=eligible_count,
            current_correct_streak=streak,
            criterion_attained_at=attained_at,
            criterion_attained_opportunity=attained_opportunity,
            last_evidence_at=ordered[-1].occurred_at if ordered else None,
        ),
        eligible_correct_count=eligible_correct_count,
        latest_evidence_eligible=latest_evidence_eligible,
    )


def calculate_skill_progress(
    observations: Iterable[EvidenceObservation],
) -> SkillProgress:
    """Reconstruct the persisted learner-skill progress."""
    return calculate_skill_progress_details(observations).progress
