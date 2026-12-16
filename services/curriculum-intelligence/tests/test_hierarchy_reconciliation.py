"""Tests for deterministic hierarchy reconciliation."""

import pytest

from app.generation.hierarchy_reconciliation import reconcile_hierarchy
from app.schemas.curriculum_hierarchy import CurriculumHierarchy


@pytest.fixture
def hierarchy():
    return CurriculumHierarchy.model_validate(
        {
            "units": [
                {
                    "title": "Algebra",
                    "derivation": "explicit",
                    "heading_fragment_ids": ["h1"],
                    "content_fragment_ids": ["c1", "c2"],
                },
                {
                    "title": "Geometry",
                    "derivation": "explicit",
                    "heading_fragment_ids": ["h2"],
                    "content_fragment_ids": ["c3"],
                },
            ],
            "rejected_headings": [
                {
                    "fragment_id": "h3",
                    "rationale": "Document heading",
                }
            ],
            "shared_context_fragment_ids": ["s1"],
        }
    )


def test_valid_hierarchy_unchanged(hierarchy):
    result, corrections = reconcile_hierarchy(hierarchy)

    assert result == hierarchy
    assert corrections == []


def test_duplicate_content_removed(hierarchy):
    hierarchy.units[0].content_fragment_ids.append("c1")

    result, corrections = reconcile_hierarchy(hierarchy)

    assert result.units[0].content_fragment_ids == ["c1", "c2"]
    assert len(corrections) == 1


def test_duplicate_heading_removed(hierarchy):
    hierarchy.units[0].heading_fragment_ids.append("h1")

    result, corrections = reconcile_hierarchy(hierarchy)

    assert result.units[0].heading_fragment_ids == ["h1"]
    assert len(corrections) == 1


def test_duplicate_shared_context_removed(hierarchy):
    hierarchy.shared_context_fragment_ids.append("s1")

    result, corrections = reconcile_hierarchy(hierarchy)

    assert result.shared_context_fragment_ids == ["s1"]
    assert len(corrections) == 1


def test_redundant_heading_rejection_removed(hierarchy):
    rejection = hierarchy.rejected_headings[0].model_copy(update={"fragment_id": "h1"})
    hierarchy.rejected_headings.append(rejection)

    result, corrections = reconcile_hierarchy(hierarchy)

    assert len(result.rejected_headings) == 1
    assert result.rejected_headings[0].fragment_id == "h3"
    assert corrections[0]["type"] == ("redundant_heading_rejection_removed")


def test_duplicate_rejection_removed(hierarchy):
    hierarchy.rejected_headings.append(hierarchy.rejected_headings[0].model_copy())

    result, corrections = reconcile_hierarchy(hierarchy)

    assert len(result.rejected_headings) == 1
    assert len(corrections) == 1


def test_cross_unit_conflict_preserved(hierarchy):
    hierarchy.units[1].content_fragment_ids.append("c1")

    result, corrections = reconcile_hierarchy(hierarchy)

    assert "c1" in result.units[0].content_fragment_ids
    assert "c1" in result.units[1].content_fragment_ids
    assert corrections == []


def test_original_hierarchy_preserved(hierarchy):
    hierarchy.units[0].content_fragment_ids.append("c1")
    original = hierarchy.model_dump()

    reconcile_hierarchy(hierarchy)

    assert hierarchy.model_dump() == original


def test_reconciliation_idempotent(hierarchy):
    hierarchy.units[0].content_fragment_ids.append("c1")

    first, first_corrections = reconcile_hierarchy(hierarchy)
    second, second_corrections = reconcile_hierarchy(first)

    assert first == second
    assert len(first_corrections) == 1
    assert second_corrections == []
