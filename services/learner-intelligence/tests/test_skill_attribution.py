from dataclasses import replace
from uuid import uuid4

import pytest

from app.models.skill_evidence import AlignmentType
from app.services.skill_attribution import (
    PublishedSkillMapping,
    VerifiedSkillOutcome,
    attribute_skill_evidence,
)


@pytest.fixture
def mapping():
    return PublishedSkillMapping(
        mapping_id=uuid4(),
        skill_id=uuid4(),
        skill_code="MATH-001",
        alignment_type="direct",
        review_status="approved",
        skill_status="active",
    )


def test_direct_mapping(mapping):
    result = attribute_skill_evidence(
        "mapped", [mapping], [VerifiedSkillOutcome(mapping.skill_id, True)]
    )

    assert len(result) == 1
    assert result[0].alignment_type == AlignmentType.DIRECT
    assert result[0].is_correct is True


def test_partial_mapping_requires_explicit_skill_outcome(mapping):
    partial = replace(mapping, alignment_type="partial")

    assert attribute_skill_evidence("mapped", [partial], []) == ()

    result = attribute_skill_evidence(
        "mapped",
        [partial],
        [VerifiedSkillOutcome(partial.skill_id, False)],
    )

    assert result[0].alignment_type == AlignmentType.PARTIAL
    assert result[0].is_correct is False


@pytest.mark.parametrize("status", ["unsupported", "ambiguous", "pending"])
def test_unresolved_objective_produces_no_evidence(mapping, status):
    assert (
        attribute_skill_evidence(status, [mapping], [VerifiedSkillOutcome(mapping.skill_id, True)])
        == ()
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"review_status": "proposed"},
        {"review_status": "rejected"},
        {"alignment_type": "supporting"},
        {"skill_status": "retired"},
    ],
)
def test_ineligible_mapping_produces_no_evidence(mapping, changes):
    modified = replace(mapping, **changes)

    assert (
        attribute_skill_evidence(
            "mapped",
            [modified],
            [VerifiedSkillOutcome(modified.skill_id, True)],
        )
        == ()
    )


def test_multiple_skills_preserve_separate_outcomes(mapping):
    second = replace(
        mapping,
        mapping_id=uuid4(),
        skill_id=uuid4(),
        skill_code="MATH-002",
    )

    result = attribute_skill_evidence(
        "mapped",
        [mapping, second],
        [
            VerifiedSkillOutcome(mapping.skill_id, True),
            VerifiedSkillOutcome(second.skill_id, False),
        ],
    )

    assert len(result) == 2
    assert result[0].is_correct is True
    assert result[1].is_correct is False


def test_duplicate_verified_outcome_rejected(mapping):
    outcome = VerifiedSkillOutcome(mapping.skill_id, True)

    with pytest.raises(ValueError, match="Duplicate verified skill outcome"):
        attribute_skill_evidence("mapped", [mapping], [outcome, outcome])


def test_unmapped_skill_is_not_attributed(mapping):
    assert (
        attribute_skill_evidence("mapped", [mapping], [VerifiedSkillOutcome(uuid4(), True)]) == ()
    )
