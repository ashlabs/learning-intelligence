"""Unit tests for canonical skill mapping review."""

from uuid import uuid4

import pytest

from app.generation.validation import CurriculumValidationError
from app.models.canonical_skill import CanonicalSkill, CanonicalSkillStatus
from app.schemas.skill_mapping import ObjectiveSkillMappingReview
from app.services.skill_mapping import validate_skill_mapping_review


@pytest.fixture
def catalog():
    return {
        name: CanonicalSkill(
            skill_id=uuid4(),
            skill_code=name,
            name=name,
            description="Canonical skill",
            subject="Mathematics",
            status=status,
        )
        for name, status in [
            ("active", CanonicalSkillStatus.ACTIVE),
            ("retired", CanonicalSkillStatus.RETIRED),
        ]
    }


def validate_review(catalog, resolution, mappings, existing):
    identifiers = {name: skill.skill_id for name, skill in catalog.items()}

    identifiers["unknown"] = uuid4()

    request = ObjectiveSkillMappingReview(
        expected_revision=1,
        resolution_status=resolution,
        resolution_rationale="Human review decision.",
        mappings=[
            {
                "skill_id": identifiers[name],
                "alignment_type": alignment,
                "review_status": status,
                "rationale": "Educational justification.",
            }
            for name, alignment, status in mappings
        ],
    )

    validate_skill_mapping_review(
        request,
        {identifiers[name] for name in existing},
        {skill.skill_id: skill for skill in catalog.values()},
    )


@pytest.mark.parametrize(
    "resolution,mappings,existing",
    [
        ("mapped", [("active", "direct", "approved")], []),
        ("mapped", [("active", "partial", "approved")], []),
        ("unsupported", [], []),
        ("unsupported", [("active", "supporting", "approved")], []),
        ("ambiguous", [("active", "partial", "proposed")], []),
        ("ambiguous", [], []),
        (
            "unsupported",
            [("retired", "direct", "rejected")],
            ["retired"],
        ),
    ],
)
def test_valid_review(catalog, resolution, mappings, existing):
    validate_review(catalog, resolution, mappings, existing)


@pytest.mark.parametrize(
    "resolution,mappings,existing,error",
    [
        (
            "mapped",
            [],
            [],
            "requires approved direct or partial alignment",
        ),
        (
            "mapped",
            [("active", "supporting", "approved")],
            [],
            "requires approved direct or partial alignment",
        ),
        (
            "unsupported",
            [("active", "direct", "approved")],
            [],
            "requires mapped resolution",
        ),
        (
            "ambiguous",
            [("active", "partial", "approved")],
            [],
            "requires mapped resolution",
        ),
        (
            "unsupported",
            [("active", "supporting", "proposed")],
            [],
            "cannot contain unreviewed proposals",
        ),
        (
            "mapped",
            [
                ("active", "direct", "approved"),
                ("active", "partial", "rejected"),
            ],
            [],
            "Duplicate skill mappings",
        ),
        (
            "mapped",
            [("unknown", "direct", "approved")],
            [],
            "Unknown canonical skill",
        ),
        (
            "unsupported",
            [("retired", "direct", "rejected")],
            [],
            "retired skill",
        ),
        (
            "mapped",
            [("retired", "direct", "approved")],
            ["retired"],
            "retired skill",
        ),
        (
            "unsupported",
            [],
            ["active"],
            "must be explicitly reviewed",
        ),
    ],
)
def test_invalid_review(
    catalog,
    resolution,
    mappings,
    existing,
    error,
):
    with pytest.raises(CurriculumValidationError, match=error):
        validate_review(catalog, resolution, mappings, existing)
