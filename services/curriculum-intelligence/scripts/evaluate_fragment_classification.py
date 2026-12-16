"""Evaluate bounded source fragment classification."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from app.core.config import CurriculumGenerationSettings
from app.extraction.documents import extract_document
from app.extraction.fragment_batching import create_fragment_batches
from app.extraction.fragment_normalization import normalize_fragments
from app.extraction.source_fragments import extract_source_fragments
from app.generation.fragment_classification import FragmentClassifier
from app.llm.factory import create_llm_provider
from app.prompts.fragment_classification import CLASSIFICATION_PROMPT_VERSION


def main():
    """Evaluate classification completeness and execution performance."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--batch-size", type=int, default=40)

    arguments = parser.parse_args()

    settings = CurriculumGenerationSettings(model=arguments.model)

    directory = arguments.output_directory
    directory.mkdir(parents=True, exist_ok=True)

    def save_json(filename, content):
        (directory / filename).write_text(
            json.dumps(content, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    extraction = extract_document(
        arguments.input.read_bytes(),
        "application/pdf",
    )

    raw = extract_source_fragments(extraction.segments)
    normalized = normalize_fragments(raw)

    batches = create_fragment_batches(
        normalized,
        max_fragments=arguments.batch_size,
    )

    save_json(
        "configuration.json",
        {
            **settings.model_dump(),
            "batch_size": arguments.batch_size,
            "classification_prompt_version": CLASSIFICATION_PROMPT_VERSION,
        },
    )

    save_json(
        "normalized_fragments.json",
        [asdict(fragment) for fragment in normalized],
    )

    classifier = FragmentClassifier(
        provider=create_llm_provider(settings),
        settings=settings,
    )

    print(
        f"Classifying {len(normalized)} fragments in {len(batches)} batches with {settings.model}",
        flush=True,
    )

    started = perf_counter()

    try:
        results = classifier.classify(batches)
    finally:
        save_json(
            "generation_attempts.json",
            classifier.diagnostics,
        )

    dispositions = [
        disposition.model_dump()
        for result in results
        for disposition in result.output.fragment_dispositions
    ]

    expected_ids = Counter(fragment.fragment_id for fragment in normalized)

    actual_ids = Counter(disposition["fragment_id"] for disposition in dispositions)

    classifications = Counter(disposition["classification"] for disposition in dispositions)

    metrics = {
        "model": settings.model,
        "raw_fragment_count": len(raw),
        "normalized_fragment_count": len(normalized),
        "batch_count": len(batches),
        "batch_sizes": [len(batch.fragments) for batch in batches],
        "classified_fragment_count": len(dispositions),
        "complete_accountability": expected_ids == actual_ids,
        "classification_distribution": dict(classifications),
        "elapsed_seconds": perf_counter() - started,
        "successful_model_calls": len(results),
        "total_attempt_count": len(classifier.diagnostics),
        "failed_attempt_count": sum(
            attempt["status"] == "failed" for attempt in classifier.diagnostics
        ),
        "input_tokens": sum(attempt.get("input_tokens") or 0 for attempt in classifier.diagnostics),
        "output_tokens": sum(
            attempt.get("output_tokens") or 0 for attempt in classifier.diagnostics
        ),
    }

    save_json("fragment_dispositions.json", dispositions)
    save_json("metrics.json", metrics)

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
