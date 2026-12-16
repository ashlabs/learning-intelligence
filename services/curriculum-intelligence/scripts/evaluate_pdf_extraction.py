"""Evaluate the existing PDF document extraction pipeline."""

import hashlib
import json
from pathlib import Path
from time import perf_counter

from app.extraction.documents import (
    DocumentExtractionError,
    extract_document,
)

INPUT_DIRECTORY = Path("data/evaluation/curricula")
REPORT_DIRECTORY = Path("data/evaluation/extraction-baseline")


def evaluate_document(path: Path) -> dict:
    """Extract document content and record baseline metrics."""
    started = perf_counter()
    content = path.read_bytes()

    result = {
        "filename": path.name,
        "file_size_bytes": len(content),
        "content_hash": hashlib.sha256(content).hexdigest(),
        "status": "failed",
    }

    try:
        extraction = extract_document(
            content,
            "application/pdf",
        )

        result.update(
            {
                "status": "succeeded",
                "segment_count": len(extraction.segments),
                "character_count": len(extraction.text),
                "word_count": len(extraction.text.split()),
            }
        )

        document_directory = REPORT_DIRECTORY / path.stem
        document_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        (document_directory / "extracted_text.txt").write_text(
            extraction.text,
            encoding="utf-8",
        )

        (document_directory / "segments.json").write_text(
            json.dumps(
                extraction.segments,
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    except (DocumentExtractionError, OSError) as error:
        result["error"] = str(error)

    result["elapsed_seconds"] = round(
        perf_counter() - started,
        3,
    )

    return result


def main() -> None:
    """Evaluate all curriculum PDF documents."""
    REPORT_DIRECTORY.mkdir(
        parents=True,
        exist_ok=True,
    )

    results = []

    for path in sorted(INPUT_DIRECTORY.glob("*.pdf")):
        print(f"\nEvaluating {path.name}", flush=True)

        result = evaluate_document(path)
        results.append(result)

        print(json.dumps(result, indent=2))

    (REPORT_DIRECTORY / "summary.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
