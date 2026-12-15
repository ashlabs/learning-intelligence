"""Assemble and validate a complete curriculum inventory."""

from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.hierarchy_validation import validate_hierarchy
from app.generation.unit_inventory import validate_unit_inventory
from app.generation.validation import (
    CurriculumValidationError,
    validate_fragment_coverage,
    validate_inventory,
)
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import (
    CurriculumInventory,
    FragmentDisposition,
    InventoryUnit,
)


def assemble_inventory(
    hierarchy: CurriculumHierarchy,
    units: list[InventoryUnit],
    fragments: list[NormalizedFragment],
    dispositions: list[FragmentDisposition],
) -> CurriculumInventory:
    """Combine validated unit inventories in curriculum order."""

    validate_hierarchy(hierarchy, dispositions)

    if len(units) != len(hierarchy.units):
        raise CurriculumValidationError("Inventory unit count does not match hierarchy")

    for group, unit in zip(
        hierarchy.units,
        units,
        strict=True,
    ):
        allowed_ids = set(
            group.heading_fragment_ids
            + group.content_fragment_ids
            + hierarchy.shared_context_fragment_ids
        )

        validate_unit_inventory(
            unit,
            group,
            [fragment for fragment in fragments if fragment.fragment_id in allowed_ids],
            [disposition for disposition in dispositions if disposition.fragment_id in allowed_ids],
        )

    inventory = CurriculumInventory(
        units=units,
        fragment_dispositions=dispositions,
    )

    segments = [
        {"segment_id": identifier}
        for identifier in dict.fromkeys(fragment.source_segment_id for fragment in fragments)
    ]

    rejected_heading_ids = {heading.fragment_id for heading in hierarchy.rejected_headings}

    validate_inventory(inventory, segments)

    validate_fragment_coverage(
        inventory,
        fragments,
        rejected_heading_ids=rejected_heading_ids,
    )

    return inventory
