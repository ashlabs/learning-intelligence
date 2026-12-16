"""Deterministic validation of batch classification results."""

from app.extraction.fragment_batching import FragmentBatch
from app.generation.validation import (
    CurriculumValidationError,
    validate_references,
)
from app.schemas.fragment_classification import (
    FragmentClassificationResult,
)


def validate_batch_classification(
    batch: FragmentBatch,
    result: FragmentClassificationResult,
) -> None:
    """Validate classification completeness and reference integrity."""

    if result.batch_id != batch.batch_id:
        raise CurriculumValidationError("Incorrect classification batch identifier")

    expected_ids = {fragment.fragment_id for fragment in batch.fragments}

    actual_ids = [disposition.fragment_id for disposition in result.fragment_dispositions]

    validate_references(actual_ids, expected_ids)

    missing = expected_ids - set(actual_ids)

    if missing:
        raise CurriculumValidationError(f"Unclassified source fragments: {sorted(missing)}")
