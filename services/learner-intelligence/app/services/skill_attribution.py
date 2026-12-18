"""Attribute verified assessment outcomes to approved canonical skills."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from app.models.skill_evidence import AlignmentType
from app.services.learning_interaction import SkillAttribution


@dataclass(frozen=True, slots=True)
class PublishedSkillMapping:
    """Skill mapping from a published curriculum revision."""

    mapping_id: UUID
    skill_id: UUID
    skill_code: str
    alignment_type: str
    review_status: str
    skill_status: str


@dataclass(frozen=True, slots=True)
class VerifiedSkillOutcome:
    """Skill-specific grading outcome from Assessment Service."""

    skill_id: UUID
    is_correct: bool


def attribute_skill_evidence(
    resolution_status: str,
    mappings: Iterable[PublishedSkillMapping],
    outcomes: Iterable[VerifiedSkillOutcome],
) -> tuple[SkillAttribution, ...]:
    """Produce evidence without inferring unverified skill outcomes."""
    if resolution_status != "mapped":
        return ()

    verified_outcomes: dict[UUID, VerifiedSkillOutcome] = {}

    for outcome in outcomes:
        if outcome.skill_id in verified_outcomes:
            raise ValueError("Duplicate verified skill outcome")

        verified_outcomes[outcome.skill_id] = outcome

    attributions = []

    for mapping in mappings:
        if mapping.review_status != "approved":
            continue

        if mapping.skill_status != "active":
            continue

        if mapping.alignment_type not in ("direct", "partial"):
            continue

        outcome = verified_outcomes.get(mapping.skill_id)

        if outcome is None:
            continue

        attributions.append(
            SkillAttribution(
                skill_id=mapping.skill_id,
                skill_code=mapping.skill_code,
                mapping_id=mapping.mapping_id,
                alignment_type=AlignmentType(mapping.alignment_type),
                is_correct=outcome.is_correct,
            )
        )

    if len({item.skill_id for item in attributions}) != len(attributions):
        raise ValueError("Duplicate approved skill mapping")

    return tuple(sorted(attributions, key=lambda item: item.skill_code))
