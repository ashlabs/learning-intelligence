"""Batched generation of canonical skill mapping proposals."""

from dataclasses import dataclass
from time import perf_counter

from app.core.config import CurriculumGenerationSettings
from app.generation.recovery import generate_with_validation
from app.generation.skill_mapping_validation import (
    reconcile_skill_mapping_resolutions,
    validate_skill_mapping_batch,
    validate_skill_mapping_input,
)
from app.llm.provider import GenerationRequest, GenerationResult, LLMProvider
from app.prompts.skill_mapping_generation import (
    SKILL_MAPPING_SYSTEM_PROMPT,
    build_skill_mapping_prompt,
)
from app.schemas.skill_mapping_generation import (
    ObjectiveSkillMappingResult,
    SkillMappingGenerationInput,
    SkillMappingGenerationOutput,
)


def create_skill_mapping_batches(
    generation_input: SkillMappingGenerationInput,
    batch_size: int,
) -> list[SkillMappingGenerationInput]:
    """Partition objectives while preserving the full skill catalog."""

    if batch_size < 1:
        raise ValueError("Batch size must be positive")

    objectives = generation_input.objectives

    return [
        generation_input.model_copy(update={"objectives": objectives[offset : offset + batch_size]})
        for offset in range(0, len(objectives), batch_size)
    ]


@dataclass(frozen=True)
class SkillMappingGenerationResult:
    """Complete mapping proposals and execution evidence."""

    results: list[ObjectiveSkillMappingResult]
    model_calls: list[GenerationResult]
    elapsed_seconds: float

    @property
    def mapping_count(self) -> int:
        return sum(len(result.mappings) for result in self.results)


class SkillMappingGenerator:
    """Coordinate validated canonical skill mapping generation."""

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
        generation_input: SkillMappingGenerationInput,
    ) -> SkillMappingGenerationResult:
        self.diagnostics = []
        started = perf_counter()

        validate_skill_mapping_input(generation_input)

        batches = create_skill_mapping_batches(
            generation_input,
            self.settings.skill_mapping_batch_size,
        )

        results = []
        model_calls = []

        for number, batch in enumerate(batches, start=1):
            result = generate_with_validation(
                provider=self.provider,
                request=GenerationRequest(
                    system_prompt=SKILL_MAPPING_SYSTEM_PROMPT,
                    user_prompt=build_skill_mapping_prompt(batch),
                    response_schema=SkillMappingGenerationOutput,
                    temperature=self.settings.temperature,
                    max_output_tokens=self.settings.max_output_tokens,
                    seed=self.settings.seed,
                ),
                validator=lambda output, batch=batch: validate_skill_mapping_batch(
                    batch,
                    SkillMappingGenerationOutput.model_validate(output.model_dump()),
                ),
                max_corrective_retries=self.settings.max_corrective_retries,
                diagnostics=self.diagnostics,
                stage=f"skill-mapping-batch-{number}",
                reconciler=reconcile_skill_mapping_resolutions,
            )

            output = SkillMappingGenerationOutput.model_validate(result.output.model_dump())

            results.extend(output.results)
            model_calls.append(result)

        validate_skill_mapping_batch(
            generation_input,
            SkillMappingGenerationOutput(results=results),
        )

        results_by_id = {result.objective_id: result for result in results}

        return SkillMappingGenerationResult(
            results=[
                results_by_id[objective.objective_id] for objective in generation_input.objectives
            ],
            model_calls=model_calls,
            elapsed_seconds=perf_counter() - started,
        )
