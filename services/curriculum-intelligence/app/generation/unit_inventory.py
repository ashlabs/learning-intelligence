"""Generate and validate inventories for individual curriculum units."""

from app.core.config import CurriculumGenerationSettings
from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.hierarchy_validation import validate_hierarchy
from app.generation.recovery import generate_with_validation
from app.generation.validation import (
    CurriculumValidationError,
    validate_fragment_coverage,
    validate_inventory,
)
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMProvider,
)
from app.prompts.unit_inventory import (
    UNIT_INVENTORY_SYSTEM_PROMPT,
    build_unit_inventory_prompt,
)
from app.schemas.curriculum_hierarchy import (
    CurriculumHierarchy,
    CurriculumUnitGroup,
)
from app.schemas.curriculum_inventory import (
    CurriculumInventory,
    FragmentDisposition,
    InventoryUnit,
)


def reconcile_unit_inventory(
    inventory: InventoryUnit,
    unit: CurriculumUnitGroup,
) -> tuple[InventoryUnit, list[dict]]:
    """Synchronize redundant scope representations."""

    reconciled = inventory.model_copy(deep=True)
    corrections = []

    # Restore heading evidence from the validated hierarchy.
    missing_headings = [
        identifier
        for identifier in unit.heading_fragment_ids
        if identifier not in reconciled.source_fragment_ids
    ]

    if missing_headings:
        reconciled.source_fragment_ids.extend(missing_headings)

        corrections.append(
            {
                "type": "unit_heading_evidence_restored",
                "unit": unit.title,
                "fragment_ids": missing_headings,
            }
        )

    for topic in reconciled.topics:
        for concept in topic.concepts:
            expected_constraints = list(
                dict.fromkeys(restriction.text for restriction in concept.scope_restrictions)
            )

            # Do not discard constraints that lack supporting evidence.
            if not set(concept.scope_constraints).issubset(expected_constraints):
                continue

            if concept.scope_constraints != expected_constraints:
                corrections.append(
                    {
                        "type": "scope_constraints_synchronized",
                        "concept": concept.text,
                        "original": concept.scope_constraints.copy(),
                        "corrected": expected_constraints,
                    }
                )

                concept.scope_constraints = expected_constraints

    return reconciled, corrections


def validate_unit_inventory(
    inventory_unit: InventoryUnit,
    unit: CurriculumUnitGroup,
    fragments: list[NormalizedFragment],
    dispositions: list[FragmentDisposition],
) -> None:
    """Validate unit identity and local evidence coverage."""

    if inventory_unit.title != unit.title:
        raise CurriculumValidationError("Unit title changed")

    if inventory_unit.derivation != unit.derivation:
        raise CurriculumValidationError("Unit derivation changed")

    inventory = CurriculumInventory(
        units=[inventory_unit],
        fragment_dispositions=dispositions,
    )

    segments = [
        {"segment_id": segment_id}
        for segment_id in dict.fromkeys(fragment.source_segment_id for fragment in fragments)
    ]

    validate_inventory(inventory, segments)
    validate_fragment_coverage(inventory, fragments)

    if not set(unit.heading_fragment_ids).issubset(inventory_unit.source_fragment_ids):
        raise CurriculumValidationError("Missing unit heading evidence")


class UnitInventoryGenerator:
    """Generate bounded inventories from a validated hierarchy."""

    def __init__(
        self,
        provider: LLMProvider,
        settings: CurriculumGenerationSettings,
    ):
        self.provider = provider
        self.settings = settings
        self.diagnostics: list[dict] = []

    def generate(
        self,
        hierarchy: CurriculumHierarchy,
        fragments: list[NormalizedFragment],
        dispositions: list[FragmentDisposition],
    ) -> list[GenerationResult]:
        """Generate inventories in curriculum order."""

        self.diagnostics = []

        validate_hierarchy(hierarchy, dispositions)

        fragment_lookup = {fragment.fragment_id: fragment for fragment in fragments}

        disposition_lookup = {disposition.fragment_id: disposition for disposition in dispositions}

        if (
            len(fragment_lookup) != len(fragments)
            or fragment_lookup.keys() != disposition_lookup.keys()
        ):
            raise CurriculumValidationError("Inconsistent inventory source fragments")

        classifications = {
            identifier: disposition.classification
            for identifier, disposition in disposition_lookup.items()
        }

        results = []

        for index, unit in enumerate(hierarchy.units, start=1):
            allowed_ids = set(
                unit.heading_fragment_ids
                + unit.content_fragment_ids
                + hierarchy.shared_context_fragment_ids
            )

            local_fragments = [
                fragment for fragment in fragments if fragment.fragment_id in allowed_ids
            ]

            local_dispositions = [
                disposition_lookup[fragment.fragment_id] for fragment in local_fragments
            ]

            result = generate_with_validation(
                provider=self.provider,
                request=GenerationRequest(
                    system_prompt=UNIT_INVENTORY_SYSTEM_PROMPT,
                    user_prompt=build_unit_inventory_prompt(
                        unit,
                        fragments,
                        classifications,
                        hierarchy.shared_context_fragment_ids,
                    ),
                    response_schema=InventoryUnit,
                    temperature=self.settings.temperature,
                    max_output_tokens=self.settings.max_output_tokens,
                    seed=self.settings.seed,
                ),
                validator=lambda output, unit=unit, fragments=local_fragments, dispositions=local_dispositions: (
                    validate_unit_inventory(
                        output,
                        unit,
                        fragments,
                        dispositions,
                    )
                ),
                max_corrective_retries=(self.settings.max_corrective_retries),
                diagnostics=self.diagnostics,
                stage=f"unit-inventory-{index}",
                reconciler=lambda output, unit=unit: reconcile_unit_inventory(
                    output,
                    unit,
                ),
            )

            results.append(result)

        return results
