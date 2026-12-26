"""Ollama implementation of the structured LLM provider."""

from time import perf_counter

import httpx2
from pydantic import ValidationError

from app.llm.provider import (
    GenerationRequest,
    GenerationResult,
    LLMOutputError,
    LLMProviderError,
)


class OllamaProvider:
    """Generate structured responses using Ollama."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: float = 600,
        context_window: int = 16384,
        thinking: bool | str = False,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.context_window = context_window
        self.thinking = thinking

    def generate(
        self,
        request: GenerationRequest,
    ) -> GenerationResult:
        """Execute a structured generation request."""
        started = perf_counter()

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": request.system_prompt,
                },
                {
                    "role": "user",
                    "content": request.user_prompt,
                },
            ],
            "stream": False,
            "think": self.thinking,
            "format": request.response_schema.model_json_schema(),
            "options": {
                "temperature": request.temperature,
                "num_ctx": self.context_window,
                "num_predict": request.max_output_tokens,
                "seed": request.seed,
            },
        }

        try:
            response = httpx2.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            )
            response.raise_for_status()
            data = response.json()

        except (httpx2.HTTPError, ValueError) as error:
            raise LLMProviderError("Ollama generation request failed") from error

        if not isinstance(data, dict):
            raise LLMOutputError("Invalid provider response")

        if not data.get("done") or data.get("done_reason") != "stop":
            raise LLMOutputError(
                "Model generation did not complete normally: "
                f"model={self.model}, "
                f"done={data.get('done')}, "
                f"reason={data.get('done_reason')}, "
                f"input_tokens={data.get('prompt_eval_count')}, "
                f"output_tokens={data.get('eval_count')}, "
                f"output_budget={request.max_output_tokens}, "
                f"context_window={self.context_window}"
            )

        try:
            output = request.response_schema.model_validate_json(
                data["message"]["content"]
            )

        except ValidationError as error:
            diagnostics = []

            for issue in error.errors(
                include_url=False,
                include_context=False,
                include_input=False,
            )[:5]:
                field_path = issue["loc"]

                if issue["type"] == "extra_forbidden":
                    field_path = (*field_path[:-1], "<unexpected-field>")

                location = ".".join(map(str, field_path)) or "<root>"
                diagnostics.append(f"{location}: {issue['type']}")

            raise LLMOutputError(
                "Model output failed structured validation: " + "; ".join(diagnostics)
            ) from None

        return GenerationResult(
            output=output,
            model=self.model,
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
            elapsed_seconds=perf_counter() - started,
            completion_reason=data["done_reason"],
        )
