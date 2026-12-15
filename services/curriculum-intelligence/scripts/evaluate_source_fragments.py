"""Evaluate deterministic curriculum source fragmentation."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from app.extraction.documents import extract_document
from app.extraction.fragment_normalization import normalize_fragments
from app.extraction.source_fragments import extract_source_fragments


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)

    args = parser.parse_args()

    media_types = {
        ".pdf": "application/pdf",
        ".txt": "text/plain",
        ".md": "text/markdown",
    }

    extraction = extract_document(
        args.input.read_bytes(),
        media_types[args.input.suffix.lower()],
    )

    fragments = extract_source_fragments(extraction.segments)

    normalized = normalize_fragments(fragments)

    metrics = {
        "source_segment_count": len(extraction.segments),
        "fragment_count": len(fragments),
        "fragment_types": dict(Counter(fragment.fragment_type for fragment in fragments)),
        "fragments_per_segment": dict(
            Counter(fragment.source_segment_id for fragment in fragments)
        ),
        "unique_fragment_ids": len({fragment.fragment_id for fragment in fragments}),
    }

    raw_identifiers = [fragment.fragment_id for fragment in fragments]

    referenced_identifiers = [
        identifier for fragment in normalized for identifier in fragment.raw_fragment_ids
    ]

    metrics.update(
        {
            "normalized_fragment_count": len(normalized),
            "merged_fragment_count": len(fragments) - len(normalized),
            "raw_evidence_preserved": (Counter(raw_identifiers) == Counter(referenced_identifiers)),
        }
    )

    args.output_directory.mkdir(parents=True, exist_ok=True)

    (args.output_directory / "fragments.json").write_text(
        json.dumps(
            [asdict(fragment) for fragment in fragments],
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    (args.output_directory / "metrics.json").write_text(
        json.dumps(metrics, indent=2),
        encoding="utf-8",
    )

    (args.output_directory / "normalized_fragments.json").write_text(
        json.dumps(
            [asdict(fragment) for fragment in normalized],
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
