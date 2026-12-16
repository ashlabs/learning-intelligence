"""Batched generation of learning objective prerequisites."""

from dataclasses import dataclass
from time import perf_counter

from app.core.config import CurriculumGenerationSettings
from app.generation.prerequisite_validation import (
    PrerequisiteCycleError,
    find_redundant_prerequisites,
    validate_prerequisite_batch,
    validate_prerequisite_graph,
)
from app.generation.recovery import generate_with_validation
from app.generation.validation import CurriculumValidationError
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMProvider,
)
from app.prompts.prerequisite_generation import (
    PREREQUISITE_GENERATION_SYSTEM_PROMPT,
    build_prerequisite_generation_prompt,
)
from app.schemas.prerequisite_generation import (
    ObjectivePrerequisiteResult,
    PrerequisiteGenerationInput,
    PrerequisiteGenerationOutput,
)


def create_prerequisite_batches(
    generation_input: PrerequisiteGenerationInput,
    batch_size: int,
) -> list[PrerequisiteGenerationInput]:
    """Partition target objectives while retaining global context."""

    if batch_size < 1:
        raise ValueError("Batch size must be positive")

    target_ids = generation_input.target_objective_ids

    return [
        generation_input.model_copy(
            update={"target_objective_ids": target_ids[offset : offset + batch_size]}
        )
        for offset in range(0, len(target_ids), batch_size)
    ]


@dataclass(frozen=True)
class PrerequisiteBatchResult:
    """Validated batch output and model execution evidence."""

    generation_input: PrerequisiteGenerationInput
    output: PrerequisiteGenerationOutput
    model_result: GenerationResult


@dataclass(frozen=True)
class PrerequisiteGenerationResult:
    """Complete validated prerequisite graph and execution evidence."""

    results: list[ObjectivePrerequisiteResult]
    model_calls: list[GenerationResult]
    redundant_relationships: list[tuple[str, str]]
    elapsed_seconds: float

    @property
    def relationship_count(self) -> int:
        """Return the total number of generated relationships."""

        return sum(len(result.prerequisites) for result in self.results)


class PrerequisiteGenerator:
    """Coordinate validated prerequisite generation."""

    def __init__(
        self,
        provider: LLMProvider,
        settings: CurriculumGenerationSettings,
    ):
        self.provider = provider
        self.settings = settings
        self.diagnostics: list[dict] = []

    def generate_batch(
        self,
        generation_input: PrerequisiteGenerationInput,
        stage: str,
        correction_context: str | None = None,
    ) -> PrerequisiteBatchResult:
        """Generate and validate prerequisites for selected objectives."""

        user_prompt = build_prerequisite_generation_prompt(generation_input)

        if correction_context:
            user_prompt += "\n\n" + correction_context

        result = generate_with_validation(
            provider=self.provider,
            request=GenerationRequest(
                system_prompt=PREREQUISITE_GENERATION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                response_schema=PrerequisiteGenerationOutput,
                temperature=self.settings.temperature,
                max_output_tokens=self.settings.max_output_tokens,
                seed=self.settings.seed,
            ),
            validator=lambda output: validate_prerequisite_batch(
                generation_input,
                PrerequisiteGenerationOutput.model_validate(output.model_dump()),
            ),
            max_corrective_retries=self.settings.max_corrective_retries,
            diagnostics=self.diagnostics,
            stage=stage,
        )

        return PrerequisiteBatchResult(
            generation_input=generation_input,
            output=PrerequisiteGenerationOutput.model_validate(result.output.model_dump()),
            model_result=result,
        )

    def generate(
        self,
        generation_input: PrerequisiteGenerationInput,
    ) -> PrerequisiteGenerationResult:
        """Generate and validate the complete prerequisite graph."""

        self.diagnostics = []
        started = perf_counter()

        objective_ids = [objective.objective_id for objective in generation_input.objectives]

        target_ids = generation_input.target_objective_ids

        if (
            len(objective_ids) != len(set(objective_ids))
            or len(target_ids) != len(set(target_ids))
            or set(target_ids) != set(objective_ids)
        ):
            raise CurriculumValidationError(
                "Complete generation requires every objective to appear exactly once as a target"
            )

        batches = create_prerequisite_batches(
            generation_input,
            self.settings.prerequisite_batch_size,
        )

        results = []
        model_calls = []

        for batch_number, batch in enumerate(batches, start=1):
            batch_result = self.generate_batch(
                batch,
                stage=f"prerequisite-batch-{batch_number}",
            )

            results.extend(batch_result.output.results)
            model_calls.append(batch_result.model_result)

        results_by_id = {result.objective_id: result for result in results}

        results = [results_by_id[identifier] for identifier in target_ids]

        results = self.correct_graph_cycles(
            generation_input,
            results,
            model_calls,
        )

        relationships = [
            (
                result.objective_id,
                prerequisite.prerequisite_objective_id,
            )
            for result in results
            for prerequisite in result.prerequisites
        ]

        validate_prerequisite_graph(
            set(objective_ids),
            relationships,
        )

        return PrerequisiteGenerationResult(
            results=results,
            model_calls=model_calls,
            redundant_relationships=find_redundant_prerequisites(relationships),
            elapsed_seconds=perf_counter() - started,
        )

    def correct_graph_cycles(
        self,
        generation_input: PrerequisiteGenerationInput,
        results: list[ObjectivePrerequisiteResult],
        model_calls: list[GenerationResult],
    ) -> list[ObjectivePrerequisiteResult]:
        """Resolve graph cycles through bounded corrective generation."""

        objective_ids = {objective.objective_id for objective in generation_input.objectives}

        results_by_id = {result.objective_id: result for result in results}

        for attempt in range(self.settings.prerequisite_max_graph_retries + 1):
            relationships = [
                (
                    result.objective_id,
                    prerequisite.prerequisite_objective_id,
                )
                for result in results_by_id.values()
                for prerequisite in result.prerequisites
            ]

            try:
                validate_prerequisite_graph(
                    objective_ids,
                    relationships,
                )

                return [
                    results_by_id[identifier]
                    for identifier in generation_input.target_objective_ids
                ]

            except PrerequisiteCycleError as error:
                if attempt >= self.settings.prerequisite_max_graph_retries:
                    raise

                affected_ids = set(error.cycle)

                correction_input = generation_input.model_copy(
                    update={
                        "target_objective_ids": [
                            identifier
                            for identifier in generation_input.target_objective_ids
                            if identifier in affected_ids
                        ]
                    }
                )

                correction_context = (
                    "The combined prerequisite graph contains a cycle:\n"
                    f"{error}\n\n"
                    f"Current relationships (target, prerequisite): "
                    f"{relationships}\n\n"
                    "Regenerate the complete prerequisite results "
                    "for the selected target objectives. Resolve the "
                    "cycle without introducing new circular dependencies. "
                    "Preserve educationally justified relationships. "
                    "Relationships for other objectives remain unchanged."
                )

                corrected_batch = self.generate_batch(
                    correction_input,
                    stage=f"prerequisite-graph-correction-{attempt + 1}",
                    correction_context=correction_context,
                )

                model_calls.append(corrected_batch.model_result)

                for result in corrected_batch.output.results:
                    results_by_id[result.objective_id] = result

        raise RuntimeError("Graph correction attempts exhausted")
