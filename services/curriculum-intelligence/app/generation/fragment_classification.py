"""Batch-based source fragment classification."""

from app.core.config import CurriculumGenerationSettings
from app.extraction.fragment_batching import FragmentBatch
from app.generation.classification_validation import (
    validate_batch_classification,
)
from app.generation.recovery import generate_with_validation
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMProvider,
)
from app.prompts.fragment_classification import (
    CLASSIFICATION_SYSTEM_PROMPT,
    build_classification_prompt,
)
from app.schemas.fragment_classification import (
    FragmentClassificationResult,
)


class FragmentClassifier:
    """Classify source fragments using bounded generation requests."""

    def __init__(
        self,
        provider: LLMProvider,
        settings: CurriculumGenerationSettings,
    ):
        self.provider = provider
        self.settings = settings
        self.diagnostics: list[dict] = []

    def classify(
        self,
        batches: list[FragmentBatch],
    ) -> list[GenerationResult]:
        """Classify all primary batches with corrective recovery."""

        self.diagnostics = []
        results = []

        for batch in batches:
            result = generate_with_validation(
                provider=self.provider,
                request=GenerationRequest(
                    system_prompt=CLASSIFICATION_SYSTEM_PROMPT,
                    user_prompt=build_classification_prompt(batch),
                    response_schema=FragmentClassificationResult,
                    temperature=self.settings.temperature,
                    max_output_tokens=self.settings.max_output_tokens,
                    seed=self.settings.seed,
                ),
                validator=lambda output, batch=batch: validate_batch_classification(
                    batch,
                    FragmentClassificationResult.model_validate(output.model_dump()),
                ),
                max_corrective_retries=(self.settings.max_corrective_retries),
                diagnostics=self.diagnostics,
                stage=f"classification-{batch.batch_id}",
            )

            results.append(result)

        return results
