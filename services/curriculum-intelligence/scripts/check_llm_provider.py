"""Verify live structured generation through the configured provider."""

from pydantic import BaseModel

from app.core.config import CurriculumGenerationSettings
from app.llm.factory import create_llm_provider
from app.llm.provider import GenerationRequest


class LearningObjective(BaseModel):
    title: str
    success_criteria: list[str]


def main() -> None:
    settings = CurriculumGenerationSettings()
    provider = create_llm_provider(settings)

    request = GenerationRequest(
        system_prompt="Generate one measurable learning objective.",
        user_prompt="Adding and subtracting integers.",
        response_schema=LearningObjective,
        temperature=settings.temperature,
        max_output_tokens=settings.max_output_tokens,
        seed=settings.seed,
    )

    result = provider.generate(request)

    print(result.output.model_dump_json(indent=2))
    print(f"Model: {result.model}")
    print(f"Input tokens: {result.input_tokens}")
    print(f"Output tokens: {result.output_tokens}")
    print(f"Elapsed seconds: {result.elapsed_seconds:.3f}")
    print(f"Completion: {result.completion_reason}")


if __name__ == "__main__":
    main()
