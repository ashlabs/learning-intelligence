"""Deterministic validation of curriculum hierarchy assignments."""

from collections import Counter

from app.generation.validation import CurriculumValidationError
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import FragmentDisposition


def validate_hierarchy(
    hierarchy: CurriculumHierarchy,
    dispositions: list[FragmentDisposition],
) -> None:
    """Validate hierarchy coverage and classification compatibility."""

    classifications = {
        disposition.fragment_id: disposition.classification for disposition in dispositions
    }

    if len(classifications) != len(dispositions):
        raise CurriculumValidationError("Duplicate classification identifiers")

    expected_ids = {
        fragment_id
        for fragment_id, classification in classifications.items()
        if classification
        not in {
            "administrative_content",
            "extraction_noise",
        }
    }

    assigned_ids: list[str] = []

    def validate_assignment(
        fragment_ids: list[str],
        allowed_classifications: set[str],
    ) -> None:
        """Validate references and permitted classifications."""

        for fragment_id in fragment_ids:
            if fragment_id not in classifications:
                raise CurriculumValidationError(f"Unknown hierarchy fragment: {fragment_id}")

            classification = classifications[fragment_id]

            if classification not in allowed_classifications:
                raise CurriculumValidationError(
                    f"Invalid hierarchy assignment: {fragment_id} ({classification})"
                )

            assigned_ids.append(fragment_id)

    for unit in hierarchy.units:
        if unit.derivation == "explicit" and not unit.heading_fragment_ids:
            raise CurriculumValidationError(f"Explicit unit lacks heading evidence: {unit.title}")

        validate_assignment(
            unit.heading_fragment_ids,
            {"structural_heading"},
        )

        validate_assignment(
            unit.content_fragment_ids,
            {
                "structural_heading",
                "educational_concept",
                "scope_restriction",
                "educational_context",
            },
        )

        if not any(
            classifications[fragment_id] in {"educational_concept", "structural_heading"}
            for fragment_id in unit.content_fragment_ids
        ):
            raise CurriculumValidationError(f"Unit lacks academic content: {unit.title}")

    validate_assignment(
        [heading.fragment_id for heading in hierarchy.rejected_headings],
        {"structural_heading"},
    )

    validate_assignment(
        hierarchy.shared_context_fragment_ids,
        {"educational_context"},
    )

    duplicates = [fragment_id for fragment_id, count in Counter(assigned_ids).items() if count > 1]

    if duplicates:
        raise CurriculumValidationError(f"Duplicate hierarchy assignments: {sorted(duplicates)}")

    missing = expected_ids - set(assigned_ids)

    if missing:
        raise CurriculumValidationError(f"Unassigned hierarchy fragments: {sorted(missing)}")
