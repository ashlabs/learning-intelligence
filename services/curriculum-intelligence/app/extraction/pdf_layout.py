"""Publisher-independent PDF layout extraction."""

from dataclasses import dataclass
from io import BytesIO

import pdfplumber


@dataclass(frozen=True)
class ExtractedTable:
    """Table content and spatial boundaries."""

    bounding_box: tuple[float, float, float, float]
    rows: list[list[str | None]]


@dataclass(frozen=True)
class PageLayout:
    """Structural information extracted from a PDF page."""

    page_number: int
    width: float
    height: float
    tables: list[ExtractedTable]
    outside_table_text: str


def is_inside_table(
    character: dict,
    tables: list[ExtractedTable],
) -> bool:
    """Determine whether a character belongs to a detected table."""
    center_x = (character["x0"] + character["x1"]) / 2
    center_y = (character["top"] + character["bottom"]) / 2

    return any(
        left <= center_x <= right and top <= center_y <= bottom
        for left, top, right, bottom in (table.bounding_box for table in tables)
    )


def extract_pdf_layout(content: bytes) -> list[PageLayout]:
    """Detect tables while preserving their spatial structure."""
    layouts = []

    with pdfplumber.open(BytesIO(content)) as document:
        for page in document.pages:
            tables = []

            for table in page.find_tables():
                rows = table.extract()

                if not any(cell and cell.strip() for row in rows for cell in row):
                    continue

                tables.append(
                    ExtractedTable(
                        bounding_box=tuple(table.bbox),
                        rows=rows,
                    )
                )

            outside_table_text = (
                page.filter(
                    lambda obj, tables=tables: (
                        obj["object_type"] != "char" or not is_inside_table(obj, tables)
                    )
                ).extract_text()
                or ""
            ).strip()

            layouts.append(
                PageLayout(
                    page_number=page.page_number,
                    width=float(page.width),
                    height=float(page.height),
                    tables=tables,
                    outside_table_text=outside_table_text,
                )
            )

    return layouts
