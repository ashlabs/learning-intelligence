"""Validate curriculum request schemas."""

import pytest
from pydantic import ValidationError

from app.schemas.curriculum import (
    CurriculumCreate,
    CurriculumUpdate,
)


def test_valid_curriculum_creation():
    request = CurriculumCreate(
        title=" Grade 7 Mathematics ",
        subject="Mathematics",
    )

    assert request.title == "Grade 7 Mathematics"
    assert request.language == "en"


@pytest.mark.parametrize(
    "attributes",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "a" * 251},
        {"subject": ""},
        {"subject": "a" * 121},
        {"language": ""},
        {"status": "approved"},
        {"created_by_account_id": "unauthorized"},
        {"draft_revision": 10},
    ],
)
def test_invalid_curriculum_creation(attributes):
    payload = {
        "title": "Mathematics",
        "subject": "Mathematics",
        **attributes,
    }

    with pytest.raises(ValidationError):
        CurriculumCreate(**payload)


@pytest.mark.parametrize(
    "attributes",
    [
        {"title": None},
        {"subject": None},
        {"language": None},
        {"title": ""},
        {"expected_revision": -1},
        {"status": "approved"},
        {"created_by_account_id": "unauthorized"},
    ],
)
def test_invalid_curriculum_update(attributes):
    payload = {
        "expected_revision": 0,
        **attributes,
    }

    with pytest.raises(ValidationError):
        CurriculumUpdate(**payload)


def test_update_requires_revision():
    with pytest.raises(ValidationError):
        CurriculumUpdate(title="Updated title")


def test_update_preserves_explicit_null():
    request = CurriculumUpdate(
        expected_revision=0,
        description=None,
    )

    assert request.model_dump(exclude_unset=True) == {
        "expected_revision": 0,
        "description": None,
    }


def test_update_excludes_unspecified_fields():
    request = CurriculumUpdate(
        expected_revision=0,
        title="Updated title",
    )

    assert request.model_dump(exclude_unset=True) == {
        "expected_revision": 0,
        "title": "Updated title",
    }
