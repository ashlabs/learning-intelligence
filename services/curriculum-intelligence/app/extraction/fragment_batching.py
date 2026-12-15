"""Deterministic batching of normalized source fragments."""

from dataclasses import dataclass

from app.extraction.fragment_normalization import NormalizedFragment


@dataclass(frozen=True)
class FragmentBatch:
    """Source fragments and neighboring contextual evidence."""

    batch_id: str
    fragments: tuple[NormalizedFragment, ...]
    preceding_context: tuple[NormalizedFragment, ...]
    following_context: tuple[NormalizedFragment, ...]


def same_table_cell(
    first: NormalizedFragment,
    second: NormalizedFragment,
) -> bool:
    """Determine whether fragments belong to the same table cell."""

    return (
        first.table_number is not None
        and first.source_segment_id == second.source_segment_id
        and first.table_number == second.table_number
        and first.row_number == second.row_number
        and first.column_number == second.column_number
    )


def create_fragment_batches(
    fragments: list[NormalizedFragment],
    max_fragments: int = 40,
    context_fragments: int = 3,
    max_characters: int = 12000,
) -> list[FragmentBatch]:
    """Create bounded batches while preserving source order."""

    if max_fragments < 1 or max_characters < 1:
        raise ValueError("Batch limits must be positive")

    if context_fragments < 0:
        raise ValueError("Context size cannot be negative")

    identifiers = [fragment.fragment_id for fragment in fragments]

    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Duplicate fragment identifiers")

    batches = []
    start = 0

    while start < len(fragments):
        end = start
        character_count = 0

        while end < len(fragments):
            fragment = fragments[end]
            fragment_length = len(fragment.text)

            if fragment_length > max_characters:
                raise ValueError(f"Fragment exceeds character budget: {fragment.fragment_id}")

            if end - start >= max_fragments or character_count + fragment_length > max_characters:
                break

            character_count += fragment_length
            end += 1

        # Avoid splitting a table cell where possible.
        if end < len(fragments):
            boundary = end

            while boundary > start and same_table_cell(
                fragments[boundary - 1],
                fragments[boundary],
            ):
                boundary -= 1

            if boundary > start:
                end = boundary

        batches.append(
            FragmentBatch(
                batch_id=f"batch-{len(batches) + 1}",
                fragments=tuple(fragments[start:end]),
                preceding_context=tuple(fragments[max(0, start - context_fragments) : start]),
                following_context=tuple(fragments[end : end + context_fragments]),
            )
        )

        start = end

    return batches
