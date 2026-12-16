"""Deterministic source fragments with structural provenance."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SourceFragment:
    """Independently identifiable fragment of extracted content."""

    fragment_id: str
    source_segment_id: str
    text: str
    fragment_type: Literal["text", "table_cell"]
    line_number: int
    table_number: int | None = None
    row_number: int | None = None
    column_number: int | None = None


def fragment_text(
    segment_id: str,
    text: str,
) -> list[SourceFragment]:
    """Create fragments from nonempty text lines."""

    return [
        SourceFragment(
            fragment_id=f"{segment_id}-text-line-{number}",
            source_segment_id=segment_id,
            text=line.strip(),
            fragment_type="text",
            line_number=number,
        )
        for number, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]


def fragment_tables(
    segment_id: str,
    tables: list[dict],
) -> list[SourceFragment]:
    """Create fragments while retaining table cell coordinates."""

    fragments = []

    for table_number, table in enumerate(tables, start=1):
        for row_number, row in enumerate(table["rows"], start=1):
            for column_number, cell in enumerate(row, start=1):
                if not cell:
                    continue

                for line_number, line in enumerate(cell.splitlines(), start=1):
                    if not line.strip():
                        continue

                    fragment_id = (
                        f"{segment_id}"
                        f"-table-{table_number}"
                        f"-row-{row_number}"
                        f"-cell-{column_number}"
                        f"-line-{line_number}"
                    )

                    fragments.append(
                        SourceFragment(
                            fragment_id=fragment_id,
                            source_segment_id=segment_id,
                            text=line.strip(),
                            fragment_type="table_cell",
                            line_number=line_number,
                            table_number=table_number,
                            row_number=row_number,
                            column_number=column_number,
                        )
                    )

    return fragments


def extract_source_fragments(
    segments: list[dict],
) -> list[SourceFragment]:
    """Generate source fragments independently of language models."""

    fragments = []

    for segment in segments:
        segment_id = segment["segment_id"]

        if segment.get("extraction_method") == "hybrid":
            if "outside_table_text" not in segment:
                raise ValueError(f"Hybrid segment requires outside_table_text: {segment_id}")

            fragments.extend(
                fragment_text(
                    segment_id,
                    segment["outside_table_text"],
                )
            )

            fragments.extend(
                fragment_tables(
                    segment_id,
                    segment["tables"],
                )
            )
        else:
            fragments.extend(
                fragment_text(
                    segment_id,
                    segment["text"],
                )
            )

    identifiers = [fragment.fragment_id for fragment in fragments]

    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Duplicate source fragment identifiers")

    if not fragments:
        raise ValueError("No source fragments extracted")

    return fragments
