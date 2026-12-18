"""Tests for structured LLM generation."""

from unittest.mock import Mock

import httpx2
import pytest
from pydantic import BaseModel

from app.core.config import CurriculumGenerationSettings
from app.llm.factory import create_llm_provider
from app.llm.ollama import OllamaProvider
from app.llm.provider import (
    GenerationRequest,
    LLMOutputError,
    LLMProviderError,
)


class ExampleOutput(BaseModel):
    """Example structured response."""

    title: str


@pytest.fixture
def provider():
    return OllamaProvider(
        base_url="http://localhost:11434",
        model="test-model",
    )


@pytest.fixture
def generation_request():
    return GenerationRequest(
        system_prompt="Generate structured content.",
        user_prompt="Generate a curriculum title.",
        response_schema=ExampleOutput,
    )


@pytest.fixture
def response_data():
    return {
        "done": True,
        "done_reason": "stop",
        "message": {
            "content": '{"title": "Mathematics"}',
        },
        "prompt_eval_count": 100,
        "eval_count": 20,
    }


@pytest.fixture
def mock_post(monkeypatch, response_data):
    response = Mock()
    response.json.return_value = response_data

    post = Mock(return_value=response)

    monkeypatch.setattr(
        "app.llm.ollama.httpx2.post",
        post,
    )

    return post


def test_successful_generation(provider, generation_request, mock_post):
    result = provider.generate(generation_request)

    assert isinstance(result.output, ExampleOutput)
    assert result.output.title == "Mathematics"
    assert result.model == "test-model"
    assert result.input_tokens == 100
    assert result.output_tokens == 20
    assert result.completion_reason == "stop"


def test_structured_request_payload(provider, generation_request, mock_post):
    provider.generate(generation_request)

    payload = mock_post.call_args.kwargs["json"]

    assert payload["model"] == "test-model"
    assert payload["stream"] is False
    assert payload["format"] == ExampleOutput.model_json_schema()
    assert payload["options"]["temperature"] == 0.0
    assert payload["options"]["num_predict"] == 8192
    assert payload["options"]["seed"] == 42


@pytest.mark.parametrize(
    "content",
    [
        "Invalid JSON",
        "{}",
        '{"title": 123}',
    ],
)
def test_invalid_structured_output(
    provider,
    generation_request,
    response_data,
    mock_post,
    content,
):
    response_data["message"]["content"] = content

    with pytest.raises(LLMOutputError):
        provider.generate(generation_request)


@pytest.mark.parametrize("reason", ["length", "error"])
def test_incomplete_generation(
    provider,
    generation_request,
    response_data,
    mock_post,
    reason,
):
    response_data["done_reason"] = reason

    with pytest.raises(LLMOutputError):
        provider.generate(generation_request)


def test_connection_failure(provider, generation_request, mock_post):
    mock_post.side_effect = httpx2.ConnectError("Connection failed")

    with pytest.raises(LLMProviderError):
        provider.generate(generation_request)


def test_provider_factory():
    settings = CurriculumGenerationSettings(
        model="custom-model",
    )

    provider = create_llm_provider(settings)

    assert isinstance(provider, OllamaProvider)
    assert provider.model == "custom-model"
