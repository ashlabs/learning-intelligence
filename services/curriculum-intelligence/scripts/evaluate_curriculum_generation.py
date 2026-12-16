"""Compare LLMs on source-grounded curriculum generation."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import httpx2

from app.extraction.documents import extract_document
from app.prompts.curriculum_structure import (
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_V2,
    SYSTEM_PROMPT_V3,
    build_generation_prompt,
)
from app.schemas.generated_curriculum import GeneratedCurriculum

MODELS = {
    "qwen3.5:9b": False,
    "gemma4:12b-mlx": False,
    "gpt-oss:20b": "low",
}

OLLAMA_URL = "http://localhost:11434/api/chat"


def evaluate_structure(
    curriculum: GeneratedCurriculum,
    segments: list[dict],
) -> dict:
    """Calculate structural and reference integrity metrics."""
    valid_references = {segment["segment_id"] for segment in segments}

    topics = [topic for unit in curriculum.units for topic in unit.topics]

    objectives = [objective for topic in topics for objective in topic.objectives]

    elements = [
        *curriculum.units,
        *topics,
        *objectives,
    ]

    references = [reference for element in elements for reference in element.source_segment_ids]

    invalid_references = [
        reference for reference in references if reference not in valid_references
    ]

    referenced_segments = set(references) & valid_references

    return {
        "unit_count": len(curriculum.units),
        "topic_count": len(topics),
        "objective_count": len(objectives),
        "success_criteria_count": sum(len(objective.success_criteria) for objective in objectives),
        "explicit_elements": sum(element.derivation == "explicit" for element in elements),
        "inferred_elements": sum(element.derivation == "inferred" for element in elements),
        "reference_count": len(references),
        "invalid_references": invalid_references,
        "reference_validity": round(
            (len(references) - len(invalid_references)) / len(references),
            4,
        ),
        "referenced_segment_count": len(referenced_segments),
        "source_segment_coverage": round(
            len(referenced_segments) / len(valid_references),
            4,
        ),
        "unreferenced_segments": sorted(valid_references - referenced_segments),
    }


def evaluate_model(
    model: str,
    thinking: bool | str,
    segments: list[dict],
    system_prompt: str,
) -> dict:
    """Generate and validate a curriculum using one model."""
    started = perf_counter()

    result = {
        "model": model,
        "thinking": thinking,
        "schema_valid": False,
    }

    try:
        response = httpx2.post(
            OLLAMA_URL,
            json={
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt,
                    },
                    {
                        "role": "user",
                        "content": build_generation_prompt(segments),
                    },
                ],
                "stream": False,
                "think": thinking,
                "format": (GeneratedCurriculum.model_json_schema()),
                "options": {
                    "temperature": 0,
                    "num_ctx": 16384,
                    "num_predict": 8192,
                    "seed": 42,
                },
                "keep_alive": 0,
            },
            timeout=600,
        )

        response.raise_for_status()

        payload = response.json()

        raw_output = payload["message"]["content"]

        generated_tokens = payload.get("eval_count", 0)

        generation_seconds = payload.get("eval_duration", 0) / 1e9

        result.update(
            {
                "elapsed_seconds": round(perf_counter() - started, 3),
                "load_seconds": round(
                    payload.get("load_duration", 0) / 1e9,
                    3,
                ),
                "input_tokens": payload.get("prompt_eval_count", 0),
                "generated_tokens": generated_tokens,
                "generation_seconds": round(generation_seconds, 3),
                "tokens_per_second": (
                    round(
                        generated_tokens / generation_seconds,
                        2,
                    )
                    if generation_seconds
                    else None
                ),
                "completion_reason": payload.get("done_reason"),
                "raw_output": raw_output,
            }
        )

        curriculum = GeneratedCurriculum.model_validate_json(raw_output)

        result.update(
            {
                "schema_valid": True,
                "metrics": evaluate_structure(curriculum, segments),
                "output": curriculum.model_dump(),
            }
        )

    except (
        httpx2.HTTPError,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        result.update(
            {
                "elapsed_seconds": round(perf_counter() - started, 3),
                "error_type": type(error).__name__,
                "error": str(error),
            }
        )

    return result


def main() -> None:
    """Execute a configurable curriculum generation experiment."""
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--output-directory",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--prompt-version",
        choices=["1.0", "2.0", "3.0"],
        default="3.0",
    )

    arguments = parser.parse_args()

    # system_prompt = SYSTEM_PROMPT_V1 if arguments.prompt_version == "1.0" else SYSTEM_PROMPT_V2
    prompts = {
        "1.0": SYSTEM_PROMPT_V1,
        "2.0": SYSTEM_PROMPT_V2,
        "3.0": SYSTEM_PROMPT_V3,
    }

    system_prompt = prompts[arguments.prompt_version]

    input_path = arguments.input
    report_directory = arguments.output_directory

    if input_path.suffix.lower() == ".json":
        source = json.loads(input_path.read_text(encoding="utf-8"))

        segments = source if isinstance(source, list) else source["extraction_segments"]

    else:
        media_types = {
            ".txt": "text/plain",
            ".md": "text/markdown",
            ".pdf": "application/pdf",
        }

        media_type = media_types.get(input_path.suffix.lower())

        if media_type is None:
            raise ValueError("Unsupported input format")

        extraction = extract_document(
            input_path.read_bytes(),
            media_type,
        )

        segments = extraction.segments

    if not segments:
        raise ValueError("No extraction segments available")

    report_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    (report_directory / "input.json").write_text(
        json.dumps(segments, indent=2),
        encoding="utf-8",
    )

    (report_directory / "configuration.json").write_text(
        json.dumps(
            {
                "prompt_version": arguments.prompt_version,
                "system_prompt": system_prompt,
                "models": MODELS,
                "temperature": 0,
                "context_window": 16384,
                "generation_budget": 8192,
                "seed": 42,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    results = []

    for model, thinking in MODELS.items():
        print(f"\nEvaluating {model}", flush=True)

        result = evaluate_model(
            model,
            thinking,
            segments,
            system_prompt,
        )

        results.append(result)

        summary = {
            key: value for key, value in result.items() if key not in ("raw_output", "output")
        }

        print(json.dumps(summary, indent=2), flush=True)

        (report_directory / "results.json").write_text(
            json.dumps(results, indent=2),
            encoding="utf-8",
        )

    print(f"\nResults saved to {report_directory}")


if __name__ == "__main__":
    main()
