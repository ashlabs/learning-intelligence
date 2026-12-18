"""Verify controlled canonical skill definitions."""

from app.core.canonical_skills import build_skill_definitions


def test_catalog_contains_eight_skills():
    assert len(build_skill_definitions()) == 8


def test_skill_identifiers_are_deterministic():
    assert build_skill_definitions() == build_skill_definitions()


def test_skill_identifiers_are_unique():
    definitions = build_skill_definitions()

    assert len({skill["skill_id"] for skill in definitions}) == 8


def test_skill_codes_are_unique():
    definitions = build_skill_definitions()

    assert len({skill["skill_code"] for skill in definitions}) == 8


def test_approved_assistments_skill_identifiers():
    expected = {
        "MATH-001": [47],
        "MATH-002": [311],
        "MATH-003": [277],
        "MATH-004": [280],
        "MATH-005": [279],
        "MATH-006": [61, 67],
        "MATH-007": [310],
        "MATH-008": [34],
    }

    actual = {
        skill["skill_code"]: skill["external_references"]["assistments_2009_2010"]["skill_ids"]
        for skill in build_skill_definitions()
    }

    assert actual == expected


def test_skill_definitions_are_complete():
    for skill in build_skill_definitions():
        assert skill["name"].strip()
        assert skill["description"].strip()
        assert skill["subject"] == "Mathematics"
