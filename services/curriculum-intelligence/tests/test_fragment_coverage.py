"""Tests for deterministic source fragment accountability."""

from copy import deepcopy

import pytest

from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.validation import (
    CurriculumValidationError,
    validate_fragment_coverage,
)
from app.schemas.curriculum_inventory import CurriculumInventory


@pytest.fixture
def fragments():
    entries = [
        ("f1", "Unit 1: Expressions"),
        ("f2", "Multiplying monomials"),
        ("f3", "Positive exponents only"),
        ("f4", "Classroom attendance policy"),
        ("f5", "©"),
    ]

    return [
        NormalizedFragment(
            fragment_id=identifier,
            source_segment_id="page-1",
            text=text,
            raw_fragment_ids=(identifier,),
            table_number=None,
            row_number=None,
            column_number=None,
        )
        for identifier, text in entries
    ]


@pytest.fixture
def inventory_data():
    return {
        "units": [
            {
                "title": "Expressions",
                "description": "Algebraic expressions",
                "derivation": "explicit",
                "source_segment_ids": ["page-1"],
                "source_fragment_ids": ["f1"],
                "topics": [
                    {
                        "title": "Monomials",
                        "description": "Operations on monomials",
                        "derivation": "inferred",
                        "source_segment_ids": ["page-1"],
                        "source_fragment_ids": ["f2"],
                        "concepts": [
                            {
                                "text": "Multiplying monomials",
                                "source_segment_id": "page-1",
                                "source_fragment_ids": ["f2"],
                                "scope_constraints": ["Positive exponents only"],
                                "scope_restrictions": [
                                    {
                                        "text": "Positive exponents only",
                                        "source_fragment_ids": ["f3"],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
        "fragment_dispositions": [
            {
                "fragment_id": identifier,
                "classification": classification,
                "rationale": "Classification based on source content",
            }
            for identifier, classification in [
                ("f1", "structural_heading"),
                ("f2", "educational_concept"),
                ("f3", "scope_restriction"),
                ("f4", "administrative_content"),
                ("f5", "extraction_noise"),
            ]
        ],
    }


def validate(data, fragments):
    validate_fragment_coverage(
        CurriculumInventory.model_validate(data),
        fragments,
    )


def get_concept(data):
    return data["units"][0]["topics"][0]["concepts"][0]


def test_complete_fragment_coverage(inventory_data, fragments):
    validate(inventory_data, fragments)


def test_missing_disposition(inventory_data, fragments):
    inventory_data["fragment_dispositions"].pop()

    with pytest.raises(
        CurriculumValidationError,
        match="Unaccounted source fragments",
    ):
        validate(inventory_data, fragments)


def test_duplicate_disposition(inventory_data, fragments):
    inventory_data["fragment_dispositions"].append(
        deepcopy(inventory_data["fragment_dispositions"][0])
    )

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate source references",
    ):
        validate(inventory_data, fragments)


def test_unknown_fragment_reference(inventory_data, fragments):
    get_concept(inventory_data)["source_fragment_ids"] = ["unknown"]

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid source references",
    ):
        validate(inventory_data, fragments)


def test_missing_concept_evidence(inventory_data, fragments):
    get_concept(inventory_data)["source_fragment_ids"] = []

    with pytest.raises(
        CurriculumValidationError,
        match="Concept missing fragment evidence",
    ):
        validate(inventory_data, fragments)


def test_uncovered_educational_fragment(inventory_data, fragments):
    get_concept(inventory_data)["source_fragment_ids"] = ["f1"]

    with pytest.raises(
        CurriculumValidationError,
        match="Uncovered educational_concept",
    ):
        validate(inventory_data, fragments)


def test_uncovered_heading(inventory_data, fragments):
    inventory_data["units"][0]["source_fragment_ids"] = []

    with pytest.raises(
        CurriculumValidationError,
        match="Uncovered structural_heading",
    ):
        validate(inventory_data, fragments)


def test_uncovered_scope_restriction(inventory_data, fragments):
    concept = get_concept(inventory_data)
    concept["scope_constraints"] = []
    concept["scope_restrictions"] = []

    with pytest.raises(
        CurriculumValidationError,
        match="Uncovered scope_restriction",
    ):
        validate(inventory_data, fragments)


def test_inconsistent_scope_constraints(inventory_data, fragments):
    get_concept(inventory_data)["scope_constraints"] = []

    with pytest.raises(
        CurriculumValidationError,
        match="Inconsistent scope restrictions",
    ):
        validate(inventory_data, fragments)


@pytest.mark.parametrize("identifier", ["f4", "f5"])
def test_excluded_content_used_as_evidence(inventory_data, fragments, identifier):
    get_concept(inventory_data)["source_fragment_ids"] = [identifier]

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid evidence classification",
    ):
        validate(inventory_data, fragments)


def test_inconsistent_source_location(inventory_data, fragments):
    get_concept(inventory_data)["source_segment_id"] = "page-2"

    with pytest.raises(
        CurriculumValidationError,
        match="Inconsistent fragment source location",
    ):
        validate(inventory_data, fragments)


def test_duplicate_input_fragments(inventory_data, fragments):
    fragments.append(fragments[0])

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate input fragment identifiers",
    ):
        validate(inventory_data, fragments)
