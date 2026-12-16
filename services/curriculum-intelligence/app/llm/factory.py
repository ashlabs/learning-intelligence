"""Construct LLM providers from capability-specific configuration."""

from app.core.config import CurriculumGenerationSettings
from app.llm.ollama import OllamaProvider
from app.llm.provider import LLMProvider


def create_llm_provider(
    settings: CurriculumGenerationSettings,
) -> LLMProvider:
    """Construct the configured generation provider."""
    return OllamaProvider(
        base_url=settings.base_url,
        model=settings.model,
        timeout_seconds=settings.timeout_seconds,
        context_window=settings.context_window,
        thinking=settings.thinking,
    )
