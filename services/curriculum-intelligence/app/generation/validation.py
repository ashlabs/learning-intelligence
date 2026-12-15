"""Deterministic validation of curriculum generation outputs."""

import re
from collections import Counter

from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_inventory import CurriculumInventory


class CurriculumValidationError(ValueError):
    """Generated curriculum violates structural or grounding rules."""


def validate_references(
    references: list[str],
    allowed_references: set[str],
) -> None:
    """Reject unsupported or duplicate source references."""

    invalid = set(references) - allowed_references

    if invalid:
        raise CurriculumValidationError(f"Invalid source references: {sorted(invalid)}")

    if len(references) != len(set(references)):
        raise CurriculumValidationError("Duplicate source references")


def normalize_concept_text(text: str) -> str:
    """Normalize concept text for duplicate comparison."""

    return re.sub(
        r"\s+",
        " ",
        text.strip().casefold(),
    ).strip("* ")


def validate_concept_groups(
    inventory: CurriculumInventory,
) -> None:
    """Reject repeated substantial concept groups."""

    seen_groups = {}

    for unit in inventory.units:
        for topic in unit.topics:
            signature = frozenset(
                normalize_concept_text(concept.text) for concept in topic.concepts
            )

            if len(signature) < 3:
                continue

            location = f"{unit.title} / {topic.title}"

            if signature in seen_groups:
                raise CurriculumValidationError(
                    f"Repeated source concept group: {seen_groups[signature]} and {location}"
                )

            seen_groups[signature] = location


def validate_inventory(
    inventory: CurriculumInventory,
    segments: list[dict],
) -> None:
    """Validate inventory source reference integrity."""

    valid_references = {segment["segment_id"] for segment in segments}

    for unit in inventory.units:
        validate_references(
            unit.source_segment_ids,
            valid_references,
        )

        for topic in unit.topics:
            validate_references(
                topic.source_segment_ids,
                set(unit.source_segment_ids),
            )

            for concept in topic.concepts:
                validate_references(
                    [concept.source_segment_id],
                    set(topic.source_segment_ids),
                )

    validate_concept_groups(inventory)


def validate_expansion(
    unit: dict,
    expansion: ExpandedUnit,
) -> None:
    """Validate coverage and grounding of expanded objectives."""

    if expansion.unit_id != unit["unit_id"]:
        raise CurriculumValidationError("Incorrect unit identifier")

    expected_topics = {topic["topic_id"]: topic for topic in unit["topics"]}

    actual_topic_ids = [topic.topic_id for topic in expansion.topics]

    if Counter(actual_topic_ids) != Counter(expected_topics.keys()):
        raise CurriculumValidationError("Missing, duplicate, or unexpected topics")

    for topic in expansion.topics:
        expected_topic = expected_topics[topic.topic_id]

        concepts = {concept["concept_id"]: concept for concept in expected_topic["concepts"]}

        covered_concepts = set()

        for objective in topic.objectives:
            concept_ids = objective.source_concept_ids

            invalid = set(concept_ids) - concepts.keys()

            if invalid:
                raise CurriculumValidationError(f"Unknown concept identifiers: {sorted(invalid)}")

            if len(concept_ids) != len(set(concept_ids)):
                raise CurriculumValidationError("Duplicate concept identifiers")

            expected_references = {
                concepts[concept_id]["source_segment_id"] for concept_id in concept_ids
            }

            validate_references(
                objective.source_segment_ids,
                expected_references,
            )

            if set(objective.source_segment_ids) != expected_references:
                raise CurriculumValidationError("Incomplete objective source references")

            if any(not criterion.strip() for criterion in objective.success_criteria):
                raise CurriculumValidationError("Empty success criterion")

            covered_concepts.update(concept_ids)

        missing = concepts.keys() - covered_concepts

        if missing:
            missing_details = [
                {
                    "concept_id": concept_id,
                    "text": concepts[concept_id]["text"],
                }
                for concept_id in sorted(missing)
            ]

            raise CurriculumValidationError(f"Uncovered source concepts: {missing_details}")
