"""Assessment generation provider factory."""

from app.core.config import AssessmentGenerationSettings
from app.llm.ollama import OllamaProvider
from app.llm.provider import LLMProvider


def create_llm_provider(
    settings: AssessmentGenerationSettings,
) -> LLMProvider:
    return OllamaProvider(
        base_url=settings.base_url,
        model=settings.model,
        timeout_seconds=settings.timeout_seconds,
        context_window=settings.context_window,
        thinking=settings.thinking,
    )
