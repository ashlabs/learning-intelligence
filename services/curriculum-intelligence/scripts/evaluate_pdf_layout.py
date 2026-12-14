"""Evaluate spatial separation of PDF text and tables."""

import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from app.extraction.pdf_layout import extract_pdf_layout

INPUT_DIRECTORY = Path("data/evaluation/curricula")
REPORT_DIRECTORY = Path("data/evaluation/hybrid-extraction")


def main() -> None:
    """Evaluate layout extraction across curriculum documents."""
    REPORT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    summary = []

    for path in sorted(INPUT_DIRECTORY.glob("*.pdf")):
        started = perf_counter()
        layouts = extract_pdf_layout(path.read_bytes())
        elapsed = perf_counter() - started

        result = {
            "filename": path.name,
            "page_count": len(layouts),
            "table_count": sum(len(page.tables) for page in layouts),
            "outside_table_characters": sum(len(page.outside_table_text) for page in layouts),
            "table_characters": sum(
                len(cell or "")
                for page in layouts
                for table in page.tables
                for row in table.rows
                for cell in row
            ),
            "elapsed_seconds": round(elapsed, 4),
        }

        (REPORT_DIRECTORY / f"{path.stem}.json").write_text(
            json.dumps(
                [asdict(page) for page in layouts],
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        summary.append(result)
        print(json.dumps(result, indent=2))

    (REPORT_DIRECTORY / "summary.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
