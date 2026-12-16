"""Evaluate curriculum hierarchy identification independently."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from app.generation.curriculum_hierarchy import (
    CurriculumHierarchyIdentifier,
)

from app.core.config import CurriculumGenerationSettings
from app.extraction.fragment_normalization import NormalizedFragment
from app.llm.factory import create_llm_provider
from app.prompts.curriculum_hierarchy import HIERARCHY_PROMPT_VERSION
from app.schemas.curriculum_inventory import FragmentDisposition


def main():
    """Evaluate hierarchy identification using saved classifications."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--classification-directory", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--model", required=True)

    arguments = parser.parse_args()

    source = arguments.classification_directory
    directory = arguments.output_directory
    directory.mkdir(parents=True, exist_ok=True)

    def load_json(filename):
        return json.loads((source / filename).read_text(encoding="utf-8"))

    def save_json(filename, content):
        (directory / filename).write_text(
            json.dumps(content, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    fragments = [
        NormalizedFragment(
            **{
                **fragment,
                "raw_fragment_ids": tuple(fragment["raw_fragment_ids"]),
            }
        )
        for fragment in load_json("normalized_fragments.json")
    ]

    dispositions = [
        FragmentDisposition.model_validate(disposition)
        for disposition in load_json("fragment_dispositions.json")
    ]

    settings = CurriculumGenerationSettings(model=arguments.model)

    save_json(
        "configuration.json",
        {
            **settings.model_dump(),
            "hierarchy_prompt_version": HIERARCHY_PROMPT_VERSION,
            "classification_directory": str(source),
            "classification_configuration": load_json("configuration.json"),
        },
    )

    identifier = CurriculumHierarchyIdentifier(
        provider=create_llm_provider(settings),
        settings=settings,
    )

    print(
        f"Identifying hierarchy for {len(fragments)} fragments with {settings.model}",
        flush=True,
    )

    started = perf_counter()

    try:
        result = identifier.identify(fragments, dispositions)
    finally:
        save_json(
            "generation_attempts.json",
            identifier.diagnostics,
        )

    hierarchy = result.output

    save_json("hierarchy.json", hierarchy.model_dump())

    metrics = {
        "model": settings.model,
        "source_fragment_count": len(fragments),
        "unit_count": len(hierarchy.units),
        "explicit_units": sum(unit.derivation == "explicit" for unit in hierarchy.units),
        "inferred_units": sum(unit.derivation == "inferred" for unit in hierarchy.units),
        "rejected_heading_count": len(hierarchy.rejected_headings),
        "shared_context_count": len(hierarchy.shared_context_fragment_ids),
        "units": [
            {
                "title": unit.title,
                "heading_count": len(unit.heading_fragment_ids),
                "content_count": len(unit.content_fragment_ids),
            }
            for unit in hierarchy.units
        ],
        "elapsed_seconds": perf_counter() - started,
        "total_attempt_count": len(identifier.diagnostics),
        "failed_attempt_count": sum(
            attempt["status"] == "failed" for attempt in identifier.diagnostics
        ),
        "input_tokens": sum(attempt.get("input_tokens") or 0 for attempt in identifier.diagnostics),
        "output_tokens": sum(
            attempt.get("output_tokens") or 0 for attempt in identifier.diagnostics
        ),
    }

    save_json("metrics.json", metrics)

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
