"""Provider-independent contract for structured LLM generation."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


class LLMProviderError(RuntimeError):
    """LLM provider communication or execution failure."""


class LLMOutputError(LLMProviderError):
    """Incomplete or invalid structured model output."""


@dataclass(frozen=True)
class GenerationRequest:
    """Configuration and input for a generation operation."""

    system_prompt: str
    user_prompt: str
    response_schema: type[BaseModel]
    temperature: float = 0.0
    max_output_tokens: int = 8192
    seed: int = 42


@dataclass(frozen=True)
class GenerationResult:
    """Validated model output and execution diagnostics."""

    output: BaseModel
    model: str
    input_tokens: int | None
    output_tokens: int | None
    elapsed_seconds: float
    completion_reason: str


class LLMProvider(Protocol):
    """Contract implemented by structured generation providers."""

    def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationResult:
        """Generate and validate a structured response."""
        ...
