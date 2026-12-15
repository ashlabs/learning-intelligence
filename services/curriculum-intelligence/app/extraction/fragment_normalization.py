"""Normalize source fragments while preserving raw evidence."""

from dataclasses import dataclass, replace

from app.extraction.source_fragments import SourceFragment


@dataclass(frozen=True)
class NormalizedFragment:
    """Logical source content linked to original evidence."""

    fragment_id: str
    source_segment_id: str
    text: str
    raw_fragment_ids: tuple[str, ...]
    table_number: int | None
    row_number: int | None
    column_number: int | None


def is_bullet(text: str) -> bool:
    """Identify explicit unordered list entries."""
    return text.startswith(("• ", "- ", "▪ ", "◦ ", "‣ "))


def is_same_cell(
    first: SourceFragment,
    second: SourceFragment,
) -> bool:
    """Check whether two fragments occupy the same table cell."""
    return (
        first.fragment_type == "table_cell"
        and second.fragment_type == "table_cell"
        and first.source_segment_id == second.source_segment_id
        and first.table_number == second.table_number
        and first.row_number == second.row_number
        and first.column_number == second.column_number
    )


def normalize_fragments(
    fragments: list[SourceFragment],
) -> list[NormalizedFragment]:
    """Combine continuation lines without discarding evidence."""

    normalized: list[NormalizedFragment] = []
    previous = None

    for fragment in fragments:
        merge_with_previous = (
            previous is not None
            and bool(normalized)
            and is_same_cell(previous, fragment)
            and fragment.line_number == previous.line_number + 1
            and is_bullet(normalized[-1].text)
            and not is_bullet(fragment.text)
            and not fragment.text.startswith(("*", "†", "‡"))
        )

        if merge_with_previous:
            current = normalized[-1]

            normalized[-1] = replace(
                current,
                text=f"{current.text} {fragment.text}",
                raw_fragment_ids=(
                    *current.raw_fragment_ids,
                    fragment.fragment_id,
                ),
            )
        else:
            normalized.append(
                NormalizedFragment(
                    fragment_id=fragment.fragment_id,
                    source_segment_id=fragment.source_segment_id,
                    text=fragment.text,
                    raw_fragment_ids=(fragment.fragment_id,),
                    table_number=fragment.table_number,
                    row_number=fragment.row_number,
                    column_number=fragment.column_number,
                )
            )

        previous = fragment

    return normalized
