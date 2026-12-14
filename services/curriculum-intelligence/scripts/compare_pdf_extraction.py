"""Compare PDF extraction approaches on curriculum documents."""

import json
from pathlib import Path
from time import perf_counter

import pdfplumber
from pypdf import PdfReader

INPUT_DIRECTORY = Path("data/evaluation/curricula")
REPORT_DIRECTORY = Path("data/evaluation/extraction-comparison")

DOCUMENTS = [
    "20207thGradeSyallbus.pdf",
    "Math-7-Curriculum-Outline.pdf",
]


def extract_pypdf(
    path: Path,
    layout: bool = False,
) -> list[str]:
    """Extract pages using pypdf."""
    reader = PdfReader(path)

    if layout:
        return [page.extract_text(extraction_mode="layout") for page in reader.pages]

    return [page.extract_text() for page in reader.pages]


def extract_pdfplumber(path: Path) -> list[str]:
    """Extract text using pdfplumber."""
    with pdfplumber.open(path) as document:
        return [page.extract_text() or "" for page in document.pages]


def extract_pdfplumber_tables(path: Path) -> list[dict]:
    """Identify and extract tables from each page."""
    with pdfplumber.open(path) as document:
        return [
            {
                "page_number": page.page_number,
                "tables": page.extract_tables(),
            }
            for page in document.pages
        ]


def evaluate_document(path: Path) -> dict:
    """Compare extraction methods for one document."""
    output_directory = REPORT_DIRECTORY / path.stem
    output_directory.mkdir(parents=True, exist_ok=True)

    methods = {
        "pypdf_default": lambda: extract_pypdf(path),
        "pypdf_layout": lambda: extract_pypdf(path, layout=True),
        "pdfplumber_text": lambda: extract_pdfplumber(path),
    }

    results = {}

    for method_name, extract in methods.items():
        started = perf_counter()

        pages = extract()

        elapsed = perf_counter() - started

        text = "\n\n".join(pages)

        (output_directory / f"{method_name}.txt").write_text(
            text,
            encoding="utf-8",
        )

        results[method_name] = {
            "page_count": len(pages),
            "nonempty_pages": sum(bool(page.strip()) for page in pages),
            "character_count": len(text),
            "word_count": len(text.split()),
            "elapsed_seconds": round(elapsed, 4),
        }

    started = perf_counter()

    tables = extract_pdfplumber_tables(path)

    elapsed = perf_counter() - started

    (output_directory / "pdfplumber_tables.json").write_text(
        json.dumps(tables, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    results["pdfplumber_tables"] = {
        "table_count": sum(len(page["tables"]) for page in tables),
        "elapsed_seconds": round(elapsed, 4),
    }

    return {
        "filename": path.name,
        "methods": results,
    }


def main() -> None:
    """Execute the extraction comparison."""
    REPORT_DIRECTORY.mkdir(parents=True, exist_ok=True)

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
