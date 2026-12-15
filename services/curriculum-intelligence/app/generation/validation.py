"""Deterministic validation of curriculum generation outputs."""

import re
from collections import Counter

from app.extraction.fragment_normalization import NormalizedFragment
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


def validate_fragment_coverage(
    inventory: CurriculumInventory,
    fragments: list[NormalizedFragment],
    rejected_heading_ids: set[str] | None = None,
) -> None:
    """Validate fragment accountability and evidence coverage."""

    fragment_lookup = {fragment.fragment_id: fragment for fragment in fragments}

    expected_ids = set(fragment_lookup)

    if len(expected_ids) != len(fragments):
        raise CurriculumValidationError("Duplicate input fragment identifiers")

    disposition_ids = [disposition.fragment_id for disposition in inventory.fragment_dispositions]

    validate_references(disposition_ids, expected_ids)

    missing = expected_ids - set(disposition_ids)

    if missing:
        raise CurriculumValidationError(f"Unaccounted source fragments: {sorted(missing)}")

    classifications = {
        disposition.fragment_id: disposition.classification
        for disposition in inventory.fragment_dispositions
    }

    covered_concepts = set()
    covered_headings = set()
    covered_restrictions = set()

    def validate_evidence(
        references: list[str],
        segment_ids: set[str],
        allowed_classifications: set[str],
    ) -> None:
        """Validate fragment references and their source locations."""

        validate_references(references, expected_ids)

        for reference in references:
            if fragment_lookup[reference].source_segment_id not in segment_ids:
                raise CurriculumValidationError(
                    f"Inconsistent fragment source location: {reference}"
                )

            if classifications[reference] not in allowed_classifications:
                raise CurriculumValidationError(f"Invalid evidence classification: {reference}")

    for unit in inventory.units:
        validate_evidence(
            unit.source_fragment_ids,
            set(unit.source_segment_ids),
            {
                "structural_heading",
                "educational_concept",
                "educational_context",
                "scope_restriction",
            },
        )

        covered_headings.update(unit.source_fragment_ids)

        for topic in unit.topics:
            validate_evidence(
                topic.source_fragment_ids,
                set(topic.source_segment_ids),
                {
                    "structural_heading",
                    "educational_concept",
                    "educational_context",
                    "scope_restriction",
                },
            )

            covered_headings.update(topic.source_fragment_ids)

            for concept in topic.concepts:
                if not concept.source_fragment_ids:
                    raise CurriculumValidationError(
                        f"Concept missing fragment evidence: {concept.text}"
                    )

                validate_evidence(
                    concept.source_fragment_ids,
                    {concept.source_segment_id},
                    {"educational_concept", "structural_heading"},
                )

                covered_concepts.update(concept.source_fragment_ids)

                covered_headings.update(
                    identifier
                    for identifier in concept.source_fragment_ids
                    if classifications[identifier] == "structural_heading"
                )

                for restriction in concept.scope_restrictions:
                    validate_evidence(
                        restriction.source_fragment_ids,
                        set(topic.source_segment_ids),
                        {"scope_restriction", "educational_concept", "structural_heading"},
                    )

                    covered_restrictions.update(restriction.source_fragment_ids)

                restriction_texts = {restriction.text for restriction in concept.scope_restrictions}

                if set(concept.scope_constraints) != restriction_texts:
                    raise CurriculumValidationError(
                        f"Inconsistent scope restrictions: {concept.text}"
                    )

    rejected_heading_ids = rejected_heading_ids or set()

    for identifier in rejected_heading_ids:
        if classifications.get(identifier) != "structural_heading":
            raise CurriculumValidationError(f"Invalid rejected heading: {identifier}")

    conflicting_headings = rejected_heading_ids & (
        covered_headings | covered_concepts | covered_restrictions
    )

    if conflicting_headings:
        raise CurriculumValidationError(
            f"Rejected headings used as evidence: {sorted(conflicting_headings)}"
        )

    covered_headings.update(rejected_heading_ids)

    required_coverage = {
        "educational_concept": covered_concepts,
        "structural_heading": covered_headings,
        "scope_restriction": covered_restrictions,
    }

    for classification, covered_ids in required_coverage.items():
        required_ids = {
            fragment_id
            for fragment_id, category in classifications.items()
            if category == classification
        }

        missing = required_ids - covered_ids

        if missing:
            raise CurriculumValidationError(
                f"Uncovered {classification} fragments: {sorted(missing)}"
            )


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
