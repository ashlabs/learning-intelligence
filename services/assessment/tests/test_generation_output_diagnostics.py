from unittest.mock import Mock

import pytest
from pydantic import BaseModel, ConfigDict

from app.llm.ollama import OllamaProvider
from app.llm.provider import GenerationRequest, LLMOutputError


class DiagnosticOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    numerator: int


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('{"numerator":', "json_invalid"),
        ('{"numerator":"PRIVATE_MARKER"}', "numerator: int_parsing"),
        (
            '{"numerator":3,"PRIVATE_MARKER":true}',
            "extra_forbidden",
        ),
    ],
)
def test_safe_output_diagnostics(monkeypatch, content, expected):
    response = Mock()
    response.json.return_value = {
        "done": True,
        "done_reason": "stop",
        "message": {"content": content},
    }

    monkeypatch.setattr(
        "app.llm.ollama.httpx2.post",
        Mock(return_value=response),
    )

    provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="test-model",
    )

    request = GenerationRequest(
        system_prompt="Test",
        user_prompt="Test",
        response_schema=DiagnosticOutput,
    )

    with pytest.raises(LLMOutputError) as captured:
        provider.generate(request)

    detail = str(captured.value)

    assert expected in detail
    assert "PRIVATE_MARKER" not in detail
