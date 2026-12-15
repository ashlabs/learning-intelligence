"""Deterministic document extraction with source provenance."""

import json
import logging
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

from app.extraction.pdf_layout import extract_pdf_layout

logger = logging.getLogger(__name__)


class DocumentExtractionError(ValueError):
    """Document content could not be extracted."""


@dataclass(frozen=True)
class ExtractionResult:
    """Extracted text and associated source segments."""

    text: str
    segments: list[dict]


def extract_pdf(content: bytes) -> ExtractionResult:
    """Extract PDF text and tables with page-level provenance."""
    segments = []

    try:
        reader = PdfReader(BytesIO(content))

        if reader.is_encrypted:
            raise DocumentExtractionError("Encrypted PDFs are not supported")

        try:
            layouts = {layout.page_number: layout for layout in extract_pdf_layout(content)}
        except Exception:
            logger.warning(
                "PDF layout extraction failed; using plain text",
                exc_info=True,
            )
            layouts = {}

        for page_number, page in enumerate(reader.pages, start=1):
            layout = layouts.get(page_number)

            segment = {
                "segment_id": f"page-{page_number}",
                "reference_type": "page",
                "page_number": page_number,
            }

            if layout and layout.tables:
                tables = [
                    {
                        "bounding_box": list(table.bounding_box),
                        "rows": table.rows,
                    }
                    for table in layout.tables
                ]

                text_parts = []

                if layout.outside_table_text:
                    text_parts.append(layout.outside_table_text)

                for number, table in enumerate(tables, start=1):
                    text_parts.append(
                        f"Table {number}:\n"
                        + json.dumps(
                            table["rows"],
                            ensure_ascii=False,
                        )
                    )

                text = "\n\n".join(text_parts)

                segment["extraction_method"] = "hybrid"
                segment["tables"] = tables
                segment["outside_table_text"] = layout.outside_table_text

            else:
                text = (page.extract_text() or "").strip()
                segment["extraction_method"] = "plain_text"

            if text:
                segment["text"] = text
                segments.append(segment)

    except DocumentExtractionError:
        raise

    except Exception as error:
        raise DocumentExtractionError("PDF text extraction failed") from error

    return build_result(segments)


def extract_text(content: bytes) -> ExtractionResult:
    """Extract plain text with original line references."""
    try:
        lines = content.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise DocumentExtractionError("Invalid UTF-8 document") from None

    segments = [
        {
            "segment_id": f"line-{number}",
            "reference_type": "line",
            "start_line": number,
            "end_line": number,
            "text": line,
        }
        for number, line in enumerate(lines, start=1)
        if line.strip()
    ]

    return build_result(segments)


def extract_markdown(content: bytes) -> ExtractionResult:
    """Extract Markdown with heading and line provenance."""
    try:
        lines = content.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise DocumentExtractionError("Invalid UTF-8 document") from None

    segments = []
    heading_path = []

    for number, line in enumerate(lines, start=1):
        stripped = line.strip()

        if not stripped:
            continue

        prefix, separator, heading = stripped.partition(" ")

        if (
            separator
            and 1 <= len(prefix) <= 6
            and all(character == "#" for character in prefix)
            and heading.strip()
        ):
            level = len(prefix)

            heading_path = [item for item in heading_path if item["level"] < level]

            heading_path.append(
                {
                    "level": level,
                    "title": heading.strip(),
                }
            )

        segments.append(
            {
                "segment_id": f"line-{number}",
                "reference_type": "line",
                "start_line": number,
                "end_line": number,
                "heading_path": [item["title"] for item in heading_path],
                "text": line,
            }
        )

    return build_result(segments)


def build_result(segments: list[dict]) -> ExtractionResult:
    """Construct a validated extraction result."""
    if not segments:
        raise DocumentExtractionError("No extractable text found")

    return ExtractionResult(
        text="\n".join(segment["text"] for segment in segments),
        segments=segments,
    )


def extract_document(
    content: bytes,
    media_type: str,
) -> ExtractionResult:
    """Dispatch document extraction by validated media type."""
    match media_type:
        case "application/pdf":
            return extract_pdf(content)

        case "text/markdown":
            return extract_markdown(content)

        case "text/plain":
            return extract_text(content)

        case _:
            raise DocumentExtractionError("Unsupported document media type")
