"""Tests for deterministic curriculum hierarchy validation."""

from copy import deepcopy

import pytest

from app.generation.hierarchy_validation import validate_hierarchy
from app.generation.validation import CurriculumValidationError
from app.schemas.curriculum_hierarchy import CurriculumHierarchy
from app.schemas.curriculum_inventory import FragmentDisposition


@pytest.fixture
def dispositions():
    classifications = {
        "f1": "structural_heading",
        "f2": "educational_concept",
        "f3": "scope_restriction",
        "f4": "structural_heading",
        "f5": "educational_context",
        "f6": "administrative_content",
        "f7": "extraction_noise",
        "f8": "structural_heading",
        "f9": "educational_concept",
    }

    return [
        FragmentDisposition(
            fragment_id=identifier,
            classification=classification,
            rationale="Reference classification",
        )
        for identifier, classification in classifications.items()
    ]


@pytest.fixture
def hierarchy_data():
    return {
        "units": [
            {
                "title": "Algebra",
                "derivation": "explicit",
                "heading_fragment_ids": ["f1"],
                "content_fragment_ids": ["f2", "f3"],
            },
            {
                "title": "Geometry",
                "derivation": "explicit",
                "heading_fragment_ids": ["f8"],
                "content_fragment_ids": ["f9"],
            },
        ],
        "rejected_headings": [
            {
                "fragment_id": "f4",
                "rationale": "General document heading",
            }
        ],
        "shared_context_fragment_ids": ["f5"],
    }


def validate(data, dispositions):
    validate_hierarchy(
        CurriculumHierarchy.model_validate(data),
        dispositions,
    )


def test_valid_hierarchy(hierarchy_data, dispositions):
    validate(hierarchy_data, dispositions)


def test_missing_fragment(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["content_fragment_ids"].remove("f3")

    with pytest.raises(
        CurriculumValidationError,
        match="Unassigned hierarchy fragments",
    ):
        validate(hierarchy_data, dispositions)


def test_duplicate_assignment(hierarchy_data, dispositions):
    hierarchy_data["units"][1]["content_fragment_ids"].append("f2")

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate hierarchy assignments",
    ):
        validate(hierarchy_data, dispositions)


def test_unknown_fragment(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["content_fragment_ids"].append("unknown")

    with pytest.raises(
        CurriculumValidationError,
        match="Unknown hierarchy fragment",
    ):
        validate(hierarchy_data, dispositions)


@pytest.mark.parametrize("identifier", ["f6", "f7"])
def test_excluded_content_rejected(hierarchy_data, dispositions, identifier):
    hierarchy_data["units"][0]["content_fragment_ids"].append(identifier)

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid hierarchy assignment",
    ):
        validate(hierarchy_data, dispositions)


def test_explicit_unit_requires_heading(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["heading_fragment_ids"] = []

    with pytest.raises(
        CurriculumValidationError,
        match="Explicit unit lacks heading evidence",
    ):
        validate(hierarchy_data, dispositions)


def test_unit_requires_academic_content(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["content_fragment_ids"] = ["f3"]

    with pytest.raises(
        CurriculumValidationError,
        match="Unit lacks academic content",
    ):
        validate(hierarchy_data, dispositions)


def test_concept_cannot_be_rejected(hierarchy_data, dispositions):
    hierarchy_data["rejected_headings"][0]["fragment_id"] = "f2"

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid hierarchy assignment",
    ):
        validate(hierarchy_data, dispositions)


def test_concept_cannot_be_shared_context(hierarchy_data, dispositions):
    hierarchy_data["shared_context_fragment_ids"].append("f2")

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid hierarchy assignment",
    ):
        validate(hierarchy_data, dispositions)


def test_duplicate_classification(hierarchy_data, dispositions):
    dispositions.append(deepcopy(dispositions[0]))

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate classification identifiers",
    ):
        validate(hierarchy_data, dispositions)


def test_inferred_unit_without_heading(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["derivation"] = "inferred"
    hierarchy_data["units"][0]["heading_fragment_ids"] = []
    hierarchy_data["units"][0]["content_fragment_ids"].append("f1")

    validate(hierarchy_data, dispositions)


def test_subordinate_heading_as_academic_content(hierarchy_data, dispositions):
    hierarchy_data["units"][0]["content_fragment_ids"] = ["f4", "f3"]
    hierarchy_data["rejected_headings"] = []

    dispositions[1] = FragmentDisposition(
        fragment_id="f2",
        classification="structural_heading",
        rationale="Chapter heading",
    )

    hierarchy_data["units"][0]["content_fragment_ids"].append("f2")

    validate(hierarchy_data, dispositions)
