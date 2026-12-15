"""Bounded recovery for structured curriculum generation."""

from collections.abc import Callable
from dataclasses import replace

from pydantic import BaseModel, ValidationError

from app.generation.validation import CurriculumValidationError
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMOutputError,
    LLMProvider,
    LLMProviderError,
)


def generate_with_validation(
    provider: LLMProvider,
    request: GenerationRequest,
    validator: Callable[[BaseModel], None],
    max_corrective_retries: int,
    diagnostics: list[dict],
    stage: str,
    reconciler: Callable | None = None,
) -> GenerationResult:
    """Generate, validate, and correct structured model output."""

    current_request = request

    for attempt in range(1, max_corrective_retries + 2):
        result = None

        diagnostic = {
            "stage": stage,
            "attempt": attempt,
            "status": "pending",
        }

        diagnostics.append(diagnostic)

        try:
            result = provider.generate(current_request)

            diagnostic.update(
                {
                    "model": result.model,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "elapsed_seconds": result.elapsed_seconds,
                    "completion_reason": result.completion_reason,
                    "output": result.output.model_dump(),
                }
            )

            if reconciler is not None:
                reconciled_output, corrections = reconciler(result.output)

                diagnostic["reconciliation_corrections"] = corrections
                diagnostic["reconciled_output"] = reconciled_output.model_dump()

                result = replace(
                    result,
                    output=reconciled_output,
                )

            validator(result.output)

            diagnostic["status"] = "succeeded"

            return result

        except (
            LLMOutputError,
            CurriculumValidationError,
            ValidationError,
        ) as error:
            diagnostic.update(
                {
                    "status": "failed",
                    "error_type": type(error).__name__,
                    "error": str(error),
                }
            )

            if attempt > max_corrective_retries:
                raise

            corrective_prompt = (
                request.user_prompt
                + "\n\nThe previous generation failed validation."
                + "\nValidation error:\n"
                + str(error)
                + "\nRegenerate the complete requested output."
                + "\nCorrect the reported defects while preserving "
                "all original requirements and source constraints."
            )

            current_request = replace(
                request,
                user_prompt=corrective_prompt,
            )
        except LLMProviderError as error:
            diagnostic.update(
                {
                    "status": "failed",
                    "error_type": type(error).__name__,
                    "error": str(error),
                }
            )
            raise

    raise RuntimeError("Generation attempts exhausted")
