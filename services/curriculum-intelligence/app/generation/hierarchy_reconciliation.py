"""Reconcile unambiguous hierarchy bookkeeping errors."""

from app.schemas.curriculum_hierarchy import CurriculumHierarchy


def reconcile_hierarchy(
    hierarchy: CurriculumHierarchy,
) -> tuple[CurriculumHierarchy, list[dict]]:
    """Resolve redundant references without changing unit associations."""

    reconciled = hierarchy.model_copy(deep=True)
    corrections: list[dict] = []

    def deduplicate(
        identifiers: list[str],
        location: str,
    ) -> list[str]:
        """Remove repeated identifiers while preserving order."""

        unique_ids = []
        seen = set()

        for identifier in identifiers:
            if identifier in seen:
                corrections.append(
                    {
                        "type": "duplicate_reference_removed",
                        "fragment_id": identifier,
                        "location": location,
                    }
                )
                continue

            seen.add(identifier)
            unique_ids.append(identifier)

        return unique_ids

    for unit in reconciled.units:
        unit.heading_fragment_ids = deduplicate(
            unit.heading_fragment_ids,
            f"{unit.title}.heading_fragment_ids",
        )

        unit.content_fragment_ids = deduplicate(
            unit.content_fragment_ids,
            f"{unit.title}.content_fragment_ids",
        )

    reconciled.shared_context_fragment_ids = deduplicate(
        reconciled.shared_context_fragment_ids,
        "shared_context_fragment_ids",
    )

    accepted_heading_ids = {
        fragment_id for unit in reconciled.units for fragment_id in unit.heading_fragment_ids
    }

    rejected_headings = []
    seen_rejections = set()

    for heading in reconciled.rejected_headings:
        if heading.fragment_id in accepted_heading_ids:
            corrections.append(
                {
                    "type": "redundant_heading_rejection_removed",
                    "fragment_id": heading.fragment_id,
                    "location": "rejected_headings",
                }
            )
            continue

        if heading.fragment_id in seen_rejections:
            corrections.append(
                {
                    "type": "duplicate_rejection_removed",
                    "fragment_id": heading.fragment_id,
                    "location": "rejected_headings",
                }
            )
            continue

        seen_rejections.add(heading.fragment_id)
        rejected_headings.append(heading)

    reconciled.rejected_headings = rejected_headings

    return reconciled, corrections
