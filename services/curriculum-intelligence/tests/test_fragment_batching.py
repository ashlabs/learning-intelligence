"""Tests for deterministic source fragment batching."""

import pytest

from app.extraction.fragment_batching import create_fragment_batches
from app.extraction.fragment_normalization import NormalizedFragment


def make_fragments(count):
    return [
        NormalizedFragment(
            fragment_id=f"fragment-{number}",
            source_segment_id="page-1",
            text=f"Concept {number}",
            raw_fragment_ids=(f"fragment-{number}",),
            table_number=None,
            row_number=None,
            column_number=None,
        )
        for number in range(1, count + 1)
    ]


def test_batch_size_limit():
    batches = create_fragment_batches(make_fragments(95))

    assert [len(batch.fragments) for batch in batches] == [40, 40, 15]


def test_complete_ordered_coverage():
    fragments = make_fragments(100)
    batches = create_fragment_batches(fragments)

    reconstructed = [fragment for batch in batches for fragment in batch.fragments]

    assert reconstructed == fragments


def test_deterministic_batching():
    fragments = make_fragments(100)

    assert create_fragment_batches(fragments) == (create_fragment_batches(fragments))


def test_neighboring_context():
    fragments = make_fragments(100)
    batches = create_fragment_batches(fragments)

    assert batches[0].preceding_context == ()
    assert batches[0].following_context == tuple(fragments[40:43])

    assert batches[1].preceding_context == tuple(fragments[37:40])
    assert batches[1].following_context == tuple(fragments[80:83])

    assert batches[-1].following_context == ()


def test_empty_input():
    assert create_fragment_batches([]) == []


def test_duplicate_identifiers_rejected():
    fragments = make_fragments(5)
    fragments.append(fragments[0])

    with pytest.raises(ValueError, match="Duplicate"):
        create_fragment_batches(fragments)


@pytest.mark.parametrize(
    "options",
    [
        {"max_fragments": 0},
        {"max_characters": 0},
        {"context_fragments": -1},
    ],
)
def test_invalid_configuration(options):
    with pytest.raises(ValueError):
        create_fragment_batches(make_fragments(5), **options)


def test_character_budget():
    batches = create_fragment_batches(
        make_fragments(20),
        max_characters=50,
    )

    assert all(sum(len(fragment.text) for fragment in batch.fragments) <= 50 for batch in batches)


def test_oversized_fragment_rejected():
    with pytest.raises(ValueError, match="exceeds character budget"):
        create_fragment_batches(
            make_fragments(1),
            max_characters=2,
        )


def test_table_cell_preserved():
    fragments = make_fragments(3)

    for number in range(4, 7):
        fragments.append(
            NormalizedFragment(
                fragment_id=f"fragment-{number}",
                source_segment_id="page-1",
                text=f"Concept {number}",
                raw_fragment_ids=(f"fragment-{number}",),
                table_number=1,
                row_number=1,
                column_number=1,
            )
        )

    batches = create_fragment_batches(
        fragments,
        max_fragments=5,
    )

    assert [len(batch.fragments) for batch in batches] == [3, 3]
