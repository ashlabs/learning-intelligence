"""Tests for batch classification validation."""

import pytest

from app.extraction.fragment_batching import create_fragment_batches
from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.classification_validation import (
    validate_batch_classification,
)
from app.generation.validation import CurriculumValidationError
from app.schemas.fragment_classification import (
    FragmentClassificationResult,
)


@pytest.fixture
def batch():
    fragments = [
        NormalizedFragment(
            fragment_id=f"f{number}",
            source_segment_id="page-1",
            text=f"Concept {number}",
            raw_fragment_ids=(f"f{number}",),
            table_number=None,
            row_number=None,
            column_number=None,
        )
        for number in range(1, 5)
    ]

    return create_fragment_batches(
        fragments,
        max_fragments=3,
    )[0]


@pytest.fixture
def classification_data():
    return {
        "batch_id": "batch-1",
        "fragment_dispositions": [
            {
                "fragment_id": identifier,
                "classification": "educational_concept",
                "rationale": "Mathematical concept",
            }
            for identifier in ["f1", "f2", "f3"]
        ],
    }


def validate(batch, data):
    validate_batch_classification(
        batch,
        FragmentClassificationResult.model_validate(data),
    )


def test_complete_classification(batch, classification_data):
    validate(batch, classification_data)


def test_incorrect_batch_identifier(batch, classification_data):
    classification_data["batch_id"] = "batch-2"

    with pytest.raises(
        CurriculumValidationError,
        match="Incorrect classification batch identifier",
    ):
        validate(batch, classification_data)


def test_missing_classification(batch, classification_data):
    classification_data["fragment_dispositions"].pop()

    with pytest.raises(
        CurriculumValidationError,
        match="Unclassified source fragments",
    ):
        validate(batch, classification_data)


def test_duplicate_classification(batch, classification_data):
    dispositions = classification_data["fragment_dispositions"]
    dispositions.append(dispositions[0].copy())

    with pytest.raises(
        CurriculumValidationError,
        match="Duplicate source references",
    ):
        validate(batch, classification_data)


@pytest.mark.parametrize("identifier", ["unknown", "f4"])
def test_invalid_fragment_reference(batch, classification_data, identifier):
    classification_data["fragment_dispositions"][0]["fragment_id"] = identifier

    with pytest.raises(
        CurriculumValidationError,
        match="Invalid source references",
    ):
        validate(batch, classification_data)
