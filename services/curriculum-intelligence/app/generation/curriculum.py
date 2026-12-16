"""Hierarchical, source-grounded curriculum generation."""

from dataclasses import dataclass, field
from time import perf_counter

from app.core.config import CurriculumGenerationSettings
from app.extraction.fragment_batching import create_fragment_batches
from app.extraction.fragment_normalization import NormalizedFragment, normalize_fragments
from app.extraction.source_fragments import SourceFragment, extract_source_fragments
from app.generation.curriculum_hierarchy import CurriculumHierarchyIdentifier
from app.generation.fragment_classification import FragmentClassifier
from app.generation.inventory_assembly import assemble_inventory
from app.generation.recovery import generate_with_validation
from app.generation.unit_inventory import UnitInventoryGenerator
from app.generation.validation import (
    CurriculumValidationError,
    validate_expansion,
    validate_fragment_coverage,
    validate_inventory,
)
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMProvider,
)
from app.prompts.curriculum_expansion import (
    EXPANSION_SYSTEM_PROMPT,
    build_expansion_prompt,
)
from app.prompts.curriculum_inventory import (
    INVENTORY_PROMPT_VERSION,
    INVENTORY_SYSTEM_PROMPT_V2,
    INVENTORY_SYSTEM_PROMPT_V3,
    build_fragment_inventory_prompt,
    build_inventory_prompt,
)
from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import CurriculumInventory, InventoryUnit
from app.schemas.generated_curriculum import GeneratedCurriculum


@dataclass(frozen=True)
class CurriculumGenerationResult:
    """Generated curriculum and supporting execution evidence."""

    curriculum: GeneratedCurriculum
    inventory: list[dict]
    expansions: list[ExpandedUnit]
    model_calls: list[GenerationResult]
    elapsed_seconds: float
    fragment_dispositions: list[dict] = field(default_factory=list)

    @property
    def source_concept_count(self) -> int:
        """Return the number of inventoried source concepts."""

        return sum(len(topic["concepts"]) for unit in self.inventory for topic in unit["topics"])


def assign_inventory_identifiers(
    inventory: CurriculumInventory,
) -> list[dict]:
    """Assign deterministic identifiers within an inventory."""

    units = []

    for unit_number, unit in enumerate(inventory.units, start=1):
        unit_data = unit.model_dump()
        unit_id = f"unit-{unit_number}"
        unit_data["unit_id"] = unit_id

        for topic_number, topic in enumerate(
            unit_data["topics"],
            start=1,
        ):
            topic_id = f"{unit_id}-topic-{topic_number}"
            topic["topic_id"] = topic_id

            for concept_number, concept in enumerate(
                topic["concepts"],
                start=1,
            ):
                concept["concept_id"] = f"{topic_id}-concept-{concept_number}"

        units.append(unit_data)

    return units


def assemble_unit(
    inventory_unit: dict,
    expansion: ExpandedUnit,
) -> dict:
    """Assemble final content while retaining the inventory hierarchy."""

    unit = {
        key: value
        for key, value in inventory_unit.items()
        if key not in {"unit_id", "topics", "source_fragment_ids"}
    }

    expanded_topics = {topic.topic_id: topic for topic in expansion.topics}

    topics = []

    for inventory_topic in inventory_unit["topics"]:
        topic = {
            key: value
            for key, value in inventory_topic.items()
            if key not in {"topic_id", "concepts", "source_fragment_ids"}
        }

        expanded_topic = expanded_topics[inventory_topic["topic_id"]]

        topic["objectives"] = [
            objective.model_dump(exclude={"source_concept_ids"})
            for objective in expanded_topic.objectives
        ]

        topics.append(topic)

    unit["topics"] = topics

    return unit


class CurriculumGenerator:
    """Coordinate inventory extraction and unit-level expansion."""

    def __init__(
        self,
        provider: LLMProvider,
        settings: CurriculumGenerationSettings,
        inventory_prompt_version: str = INVENTORY_PROMPT_VERSION,
    ):
        self.provider = provider
        self.settings = settings
        if inventory_prompt_version not in {"2.0", "3.0", "4.0"}:
            raise ValueError("Unsupported inventory prompt version")
        self.inventory_prompt_version = inventory_prompt_version
        self.diagnostics: list[dict] = []
        self.raw_fragments: list[SourceFragment] = []
        self.normalized_fragments: list[NormalizedFragment] = []

    def generate(
        self,
        segments: list[dict],
    ) -> CurriculumGenerationResult:
        """Generate and validate a complete curriculum draft."""

        self.diagnostics = []
        self.raw_fragments = []
        self.normalized_fragments = []
        if not segments:
            raise CurriculumValidationError("No source segments available")

        segment_ids = [segment["segment_id"] for segment in segments]

        if len(segment_ids) != len(set(segment_ids)):
            raise CurriculumValidationError("Source segment identifiers must be unique")

        started = perf_counter()
        model_calls = []

        if self.inventory_prompt_version == "4.0":
            inventory, inventory_calls = self.generate_decomposed_inventory(segments)
            model_calls.extend(inventory_calls)
        else:
            use_fragments = self.inventory_prompt_version == "3.0"

            if use_fragments:
                self.raw_fragments = extract_source_fragments(segments)
                self.normalized_fragments = normalize_fragments(self.raw_fragments)
                system_prompt = INVENTORY_SYSTEM_PROMPT_V3
                user_prompt = build_fragment_inventory_prompt(self.normalized_fragments)
            else:
                system_prompt = INVENTORY_SYSTEM_PROMPT_V2
                user_prompt = build_inventory_prompt(segments)

            def validate_inventory_output(output):
                """Apply all active inventory checks within corrective recovery."""
                inventory = CurriculumInventory.model_validate(output.model_dump())
                validate_inventory(inventory, segments)
                if use_fragments:
                    validate_fragment_coverage(inventory, self.normalized_fragments)

            inventory_result = generate_with_validation(
                provider=self.provider,
                request=GenerationRequest(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_schema=CurriculumInventory,
                    temperature=self.settings.temperature,
                    max_output_tokens=self.settings.max_output_tokens,
                    seed=self.settings.seed,
                ),
                validator=validate_inventory_output,
                max_corrective_retries=self.settings.max_corrective_retries,
                diagnostics=self.diagnostics,
                stage="inventory",
            )

            model_calls.append(inventory_result)

            inventory = CurriculumInventory.model_validate(inventory_result.output.model_dump())

        identified_units = assign_inventory_identifiers(inventory)

        generated_units = []
        expansions = []

        for unit in identified_units:
            expansion_result = generate_with_validation(
                provider=self.provider,
                request=GenerationRequest(
                    system_prompt=EXPANSION_SYSTEM_PROMPT,
                    user_prompt=build_expansion_prompt(unit),
                    response_schema=ExpandedUnit,
                    temperature=self.settings.temperature,
                    max_output_tokens=self.settings.max_output_tokens,
                    seed=self.settings.seed,
                ),
                validator=lambda output, unit=unit: validate_expansion(
                    unit,
                    ExpandedUnit.model_validate(output.model_dump()),
                ),
                max_corrective_retries=self.settings.max_corrective_retries,
                diagnostics=self.diagnostics,
                stage=unit["unit_id"],
            )

            model_calls.append(expansion_result)

            expansion = ExpandedUnit.model_validate(expansion_result.output.model_dump())

            validate_expansion(unit, expansion)

            expansions.append(expansion)

            generated_units.append(assemble_unit(unit, expansion))

        curriculum = GeneratedCurriculum.model_validate({"units": generated_units})

        return CurriculumGenerationResult(
            curriculum=curriculum,
            inventory=identified_units,
            expansions=expansions,
            model_calls=model_calls,
            elapsed_seconds=perf_counter() - started,
            fragment_dispositions=[item.model_dump() for item in inventory.fragment_dispositions],
        )

    def generate_decomposed_inventory(
        self,
        segments: list[dict],
    ) -> tuple[CurriculumInventory, list[GenerationResult]]:
        """Generate an inventory through bounded, validated stages."""

        self.raw_fragments = extract_source_fragments(segments)

        self.normalized_fragments = normalize_fragments(self.raw_fragments)

        batches = create_fragment_batches(self.normalized_fragments)

        model_calls = []

        classifier = FragmentClassifier(
            self.provider,
            self.settings,
        )

        try:
            classification_results = classifier.classify(batches)
        finally:
            self.diagnostics.extend(classifier.diagnostics)

        model_calls.extend(classification_results)

        dispositions = [
            disposition
            for result in classification_results
            for disposition in result.output.fragment_dispositions
        ]

        identifier = CurriculumHierarchyIdentifier(
            self.provider,
            self.settings,
        )

        try:
            hierarchy_result = identifier.identify(
                self.normalized_fragments,
                dispositions,
            )
        finally:
            self.diagnostics.extend(identifier.diagnostics)

        model_calls.append(hierarchy_result)

        hierarchy = CurriculumHierarchy.model_validate(hierarchy_result.output.model_dump())

        generator = UnitInventoryGenerator(
            self.provider,
            self.settings,
        )

        try:
            unit_results = generator.generate(
                hierarchy,
                self.normalized_fragments,
                dispositions,
            )
        finally:
            self.diagnostics.extend(generator.diagnostics)

        model_calls.extend(unit_results)

        inventory = assemble_inventory(
            hierarchy=hierarchy,
            units=[
                InventoryUnit.model_validate(result.output.model_dump()) for result in unit_results
            ],
            fragments=self.normalized_fragments,
            dispositions=dispositions,
        )

        return inventory, model_calls
