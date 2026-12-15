"""Tests for deterministic source fragmentation and normalization."""

from collections import Counter

import pytest

from app.extraction.fragment_normalization import normalize_fragments
from app.extraction.source_fragments import extract_source_fragments


def make_table_segment(rows):
    """Construct a representative hybrid extraction segment."""
    return {
        "segment_id": "page-1",
        "extraction_method": "hybrid",
        "outside_table_text": "",
        "tables": [{"rows": rows}],
        "text": "Serialized table content",
    }


def test_plain_text_fragmentation():
    segments = [
        {
            "segment_id": "page-1",
            "text": "First line\n\nSecond line",
        }
    ]

    fragments = extract_source_fragments(segments)

    assert len(fragments) == 2
    assert [f.text for f in fragments] == [
        "First line",
        "Second line",
    ]
    assert [f.line_number for f in fragments] == [1, 3]


def test_table_coordinates_preserved():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["Heading A", "Heading B"],
                    ["Concept A", "Concept B"],
                ]
            )
        ]
    )

    assert len(fragments) == 4
    assert [(f.row_number, f.column_number) for f in fragments] == [(1, 1), (1, 2), (2, 1), (2, 2)]


def test_empty_table_cells_ignored():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["Concept A", None, "", "  "],
                ]
            )
        ]
    )

    assert len(fragments) == 1
    assert fragments[0].text == "Concept A"


def test_hybrid_content_not_duplicated():
    segment = make_table_segment([["Concept A"]])
    segment["outside_table_text"] = "Curriculum overview"

    fragments = extract_source_fragments([segment])

    assert [f.text for f in fragments] == [
        "Curriculum overview",
        "Concept A",
    ]


def test_duplicate_fragment_identifiers_rejected():
    segment = {
        "segment_id": "page-1",
        "text": "Concept A",
    }

    with pytest.raises(ValueError, match="Duplicate"):
        extract_source_fragments([segment, segment])


def test_empty_source_rejected():
    with pytest.raises(ValueError, match="No source fragments"):
        extract_source_fragments([])


def test_missing_hybrid_metadata_rejected():
    segment = make_table_segment([["Concept A"]])
    del segment["outside_table_text"]

    with pytest.raises(ValueError, match="outside_table_text"):
        extract_source_fragments([segment])


def test_wrapped_bullet_normalization():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["• Compound Probability\n(independent events only)"],
                ]
            )
        ]
    )

    normalized = normalize_fragments(fragments)

    assert len(normalized) == 1
    assert normalized[0].text == ("• Compound Probability (independent events only)")
    assert len(normalized[0].raw_fragment_ids) == 2


def test_distinct_bullets_not_merged():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["• Concept A\n• Concept B"],
                ]
            )
        ]
    )

    assert len(normalize_fragments(fragments)) == 2


@pytest.mark.parametrize("marker", ["*", "†", "‡"])
def test_footnote_not_merged(marker):
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    [f"• Concept A\n{marker}Scope restriction"],
                ]
            )
        ]
    )

    normalized = normalize_fragments(fragments)

    assert len(normalized) == 2
    assert normalized[1].text == f"{marker}Scope restriction"


def test_table_cell_boundaries_preserved():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["• Concept A", "Independent heading"],
                ]
            )
        ]
    )

    assert len(normalize_fragments(fragments)) == 2


def test_table_row_boundaries_preserved():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["• Concept A"],
                    ["Independent heading"],
                ]
            )
        ]
    )

    assert len(normalize_fragments(fragments)) == 2


def test_blank_line_prevents_merging():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    ["• Concept A\n\nIndependent text"],
                ]
            )
        ]
    )

    assert len(normalize_fragments(fragments)) == 2


def test_plain_text_not_merged():
    fragments = extract_source_fragments(
        [
            {
                "segment_id": "page-1",
                "text": "• Concept A\nIndependent text",
            }
        ]
    )

    assert len(normalize_fragments(fragments)) == 2


def test_normalization_preserves_all_raw_evidence():
    fragments = extract_source_fragments(
        [
            make_table_segment(
                [
                    [
                        "• Concept A\nContinuation\n• Concept B",
                        "• Concept C\n*Scope restriction",
                    ],
                ]
            )
        ]
    )

    normalized = normalize_fragments(fragments)

    assert Counter(
        identifier for fragment in normalized for identifier in fragment.raw_fragment_ids
    ) == Counter(fragment.fragment_id for fragment in fragments)
