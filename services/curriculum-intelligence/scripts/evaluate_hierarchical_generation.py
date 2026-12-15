"""Evaluate the hierarchical curriculum generation pipeline."""

import argparse
import json
from pathlib import Path

from app.core.config import CurriculumGenerationSettings
from app.extraction.documents import extract_document
from app.generation.curriculum import CurriculumGenerator
from app.llm.factory import create_llm_provider
from app.prompts.curriculum_expansion import EXPANSION_PROMPT_VERSION
from app.prompts.curriculum_inventory import INVENTORY_PROMPT_VERSION
from scripts.evaluate_curriculum_generation import evaluate_structure


def main():
    """Generate and evaluate a source-grounded curriculum."""

    parser = argparse.ArgumentParser()

    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--model", required=True)

    arguments = parser.parse_args()

    settings = CurriculumGenerationSettings(model=arguments.model)

    media_types = {
        ".pdf": "application/pdf",
        ".txt": "text/plain",
        ".md": "text/markdown",
    }

    extraction = extract_document(
        arguments.input.read_bytes(),
        media_types[arguments.input.suffix.lower()],
    )

    directory = arguments.output_directory
    directory.mkdir(parents=True, exist_ok=True)

    def save_json(filename, content):
        (directory / filename).write_text(
            json.dumps(content, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    save_json("input.json", extraction.segments)

    save_json(
        "configuration.json",
        {
            **settings.model_dump(),
            "inventory_prompt_version": INVENTORY_PROMPT_VERSION,
            "expansion_prompt_version": EXPANSION_PROMPT_VERSION,
        },
    )

    generator = CurriculumGenerator(
        provider=create_llm_provider(settings),
        settings=settings,
    )

    print(f"Generating with {settings.model}", flush=True)

    try:
        result = generator.generate(extraction.segments)
    finally:
        save_json(
            "generation_attempts.json",
            generator.diagnostics,
        )

    metrics = evaluate_structure(
        result.curriculum,
        extraction.segments,
    )

    metrics.update(
        {
            "model": settings.model,
            "source_concept_count": result.source_concept_count,
            "inventory_concept_coverage": 1.0,
            "model_call_count": len(result.model_calls),
            "elapsed_seconds": result.elapsed_seconds,
            "input_tokens": sum(call.input_tokens or 0 for call in result.model_calls),
            "output_tokens": sum(call.output_tokens or 0 for call in result.model_calls),
            "total_attempt_count": len(generator.diagnostics),
            "corrective_retry_count": sum(
                attempt["attempt"] > 1 for attempt in generator.diagnostics
            ),
            "failed_attempt_count": sum(
                attempt["status"] == "failed" for attempt in generator.diagnostics
            ),
        }
    )

    save_json("inventory.json", result.inventory)
    save_json(
        "expansions.json",
        [expansion.model_dump() for expansion in result.expansions],
    )
    save_json(
        "curriculum.json",
        result.curriculum.model_dump(),
    )
    save_json(
        "model_calls.json",
        [
            {
                "model": call.model,
                "input_tokens": call.input_tokens,
                "output_tokens": call.output_tokens,
                "elapsed_seconds": call.elapsed_seconds,
                "completion_reason": call.completion_reason,
            }
            for call in result.model_calls
        ],
    )
    save_json("metrics.json", metrics)

    print(json.dumps(metrics, indent=2))
    print(f"Results saved to {directory}")


if __name__ == "__main__":
    main()
