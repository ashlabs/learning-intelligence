"""Tests for bounded generation recovery."""

from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from app.generation.recovery import generate_with_validation
from app.generation.validation import CurriculumValidationError
from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMOutputError,
    LLMProviderError,
)


class ExampleOutput(BaseModel):
    title: str


@pytest.fixture
def generation_request():
    return GenerationRequest(
        system_prompt="Generate structured content.",
        user_prompt="Generate a learning objective.",
        response_schema=ExampleOutput,
    )


@pytest.fixture
def valid_result():
    return GenerationResult(
        output=ExampleOutput(title="Integers"),
        model="test-model",
        input_tokens=100,
        output_tokens=20,
        elapsed_seconds=0.1,
        completion_reason="stop",
    )


def execute_recovery(
    provider,
    request,
    validator,
    diagnostics,
    retries=2,
):
    return generate_with_validation(
        provider=provider,
        request=request,
        validator=validator,
        max_corrective_retries=retries,
        diagnostics=diagnostics,
        stage="test-stage",
    )


def test_first_attempt_success(generation_request, valid_result):
    provider = Mock()
    provider.generate.return_value = valid_result

    diagnostics = []

    result = execute_recovery(provider, generation_request, Mock(), diagnostics)

    assert result == valid_result
    assert provider.generate.call_count == 1
    assert len(diagnostics) == 1
    assert diagnostics[0]["status"] == "succeeded"


def test_successful_corrective_retry(generation_request, valid_result):
    provider = Mock()
    provider.generate.return_value = valid_result

    validator = Mock(
        side_effect=[
            CurriculumValidationError("Missing concept: Integers"),
            None,
        ]
    )

    diagnostics = []

    result = execute_recovery(provider, generation_request, validator, diagnostics)

    assert result == valid_result
    assert provider.generate.call_count == 2
    assert diagnostics[0]["status"] == "failed"
    assert diagnostics[1]["status"] == "succeeded"

    retry_request = provider.generate.call_args_list[1].args[0]

    assert "Missing concept: Integers" in retry_request.user_prompt
    assert generation_request.user_prompt in retry_request.user_prompt
    assert retry_request.response_schema == generation_request.response_schema


def test_retry_exhaustion(generation_request, valid_result):
    provider = Mock()
    provider.generate.return_value = valid_result

    validator = Mock(side_effect=CurriculumValidationError("Missing concept"))

    diagnostics = []

    with pytest.raises(CurriculumValidationError):
        execute_recovery(provider, generation_request, validator, diagnostics)

    assert provider.generate.call_count == 3
    assert len(diagnostics) == 3

    assert all(attempt["status"] == "failed" for attempt in diagnostics)


def test_recovery_from_invalid_output(generation_request, valid_result):
    provider = Mock()

    provider.generate.side_effect = [
        LLMOutputError("Invalid structured output"),
        valid_result,
    ]

    diagnostics = []

    result = execute_recovery(provider, generation_request, Mock(), diagnostics)

    assert result == valid_result
    assert provider.generate.call_count == 2
    assert diagnostics[0]["error_type"] == "LLMOutputError"
    assert diagnostics[1]["status"] == "succeeded"


def test_provider_failure_is_not_retried(generation_request):
    provider = Mock()

    provider.generate.side_effect = LLMProviderError("Connection failed")

    diagnostics = []

    with pytest.raises(LLMProviderError):
        execute_recovery(provider, generation_request, Mock(), diagnostics)

    assert provider.generate.call_count == 1


def test_recovery_disabled(generation_request, valid_result):
    provider = Mock()
    provider.generate.return_value = valid_result

    validator = Mock(side_effect=CurriculumValidationError("Missing concept"))

    diagnostics = []

    with pytest.raises(CurriculumValidationError):
        execute_recovery(
            provider,
            generation_request,
            validator,
            diagnostics,
            retries=0,
        )

    assert provider.generate.call_count == 1
    assert len(diagnostics) == 1
    assert diagnostics[0]["status"] == "failed"
