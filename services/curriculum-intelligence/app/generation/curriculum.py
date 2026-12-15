"""Hierarchical, source-grounded curriculum generation."""

from dataclasses import dataclass
from time import perf_counter

from app.core.config import CurriculumGenerationSettings
from app.generation.recovery import generate_with_validation
from app.generation.validation import (
    CurriculumValidationError,
    validate_expansion,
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
    INVENTORY_SYSTEM_PROMPT,
    build_inventory_prompt,
)
from app.schemas.curriculum_expansion import ExpandedUnit
from app.schemas.curriculum_inventory import CurriculumInventory
from app.schemas.generated_curriculum import GeneratedCurriculum


@dataclass(frozen=True)
class CurriculumGenerationResult:
    """Generated curriculum and supporting execution evidence."""

    curriculum: GeneratedCurriculum
    inventory: list[dict]
    expansions: list[ExpandedUnit]
    model_calls: list[GenerationResult]
    elapsed_seconds: float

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

    unit = {key: value for key, value in inventory_unit.items() if key not in {"unit_id", "topics"}}

    expanded_topics = {topic.topic_id: topic for topic in expansion.topics}

    topics = []

    for inventory_topic in inventory_unit["topics"]:
        topic = {
            key: value
            for key, value in inventory_topic.items()
            if key not in {"topic_id", "concepts"}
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
    ):
        self.provider = provider
        self.settings = settings
        self.diagnostics: list[dict] = []

    def generate(
        self,
        segments: list[dict],
    ) -> CurriculumGenerationResult:
        """Generate and validate a complete curriculum draft."""

        self.diagnostics = []
        if not segments:
            raise CurriculumValidationError("No source segments available")

        segment_ids = [segment["segment_id"] for segment in segments]

        if len(segment_ids) != len(set(segment_ids)):
            raise CurriculumValidationError("Source segment identifiers must be unique")

        started = perf_counter()
        model_calls = []

        inventory_result = generate_with_validation(
            provider=self.provider,
            request=GenerationRequest(
                system_prompt=INVENTORY_SYSTEM_PROMPT,
                user_prompt=build_inventory_prompt(segments),
                response_schema=CurriculumInventory,
                temperature=self.settings.temperature,
                max_output_tokens=self.settings.max_output_tokens,
                seed=self.settings.seed,
            ),
            validator=lambda output: validate_inventory(
                CurriculumInventory.model_validate(output.model_dump()),
                segments,
            ),
            max_corrective_retries=self.settings.max_corrective_retries,
            diagnostics=self.diagnostics,
            stage="inventory",
        )

        model_calls.append(inventory_result)

        inventory = CurriculumInventory.model_validate(inventory_result.output.model_dump())

        validate_inventory(inventory, segments)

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
        )
