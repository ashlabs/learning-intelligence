from dataclasses import replace
from uuid import uuid4

import pytest

from app.models.assessment_item import ItemDifficulty, ItemOrigin, ItemStatus
from app.schemas.assessment_item import (
    AssessmentItemDraft,
    SourceSegmentReference,
)
from app.schemas.math_item import MathItemCandidate
from app.services.item_admission import (
    ItemScopeError,
    ItemStateError,
    ResolvedAssessmentScope,
    create_item_draft,
    retire_item,
    revise_item_draft,
    verify_item_draft,
)


@pytest.fixture
def scope():
    return ResolvedAssessmentScope(
        curriculum_id=uuid4(),
        curriculum_revision=15,
        objective_id=uuid4(),
        curriculum_status="approved",
        subject="Mathematics",
        skill_id=uuid4(),
        alignment_type="direct",
        classification_skill_code="MATH-003",
    )


def make_draft(
    scope,
    expression="2+3",
    answer="5",
    difficulty=ItemDifficulty.FOUNDATIONAL,
    references=(),
):
    return AssessmentItemDraft(
        curriculum_id=scope.curriculum_id,
        curriculum_revision=scope.curriculum_revision,
        objective_id=scope.objective_id,
        skill_id=scope.skill_id,
        difficulty=difficulty,
        source_references=references,
        candidate=MathItemCandidate.model_validate(
            {
                "question_type": "numeric",
                "problem": {
                    "problem_type": "arithmetic",
                    "expression": expression,
                },
                "proposed_answer": {"value": answer},
            }
        ),
    )


def create(session, scope, **kwargs):
    return create_item_draft(
        session,
        make_draft(scope, **kwargs),
        scope,
        origin=ItemOrigin.INSTRUCTOR_PROVIDED,
        account_id=uuid4(),
    )


def test_successful_admission(database_session, scope):
    item = create(database_session, scope)

    assert item.status == ItemStatus.DRAFT

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.VALIDATED
    assert len(result.problem_signature) == 64
    assert result.validated_at is not None
    assert result.question_content["prompt"] == "Evaluate: 2+3"
    assert "proposed_answer" not in result.question_content


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"answer": "6"}, "invalid_proposed_answer"),
        (
            {"difficulty": ItemDifficulty.ADVANCED},
            "difficulty_mismatch",
        ),
        (
            {"expression": "2*3", "answer": "6"},
            "incompatible_skill_policy",
        ),
    ],
)
def test_rejected_admissions(database_session, scope, overrides, reason):
    item = create(database_session, scope, **overrides)

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.REJECTED
    assert result.verification_metadata["reason"] == reason
    assert result.question_content is None
    assert result.validated_at is None


def test_duplicate_admission(database_session, scope):
    first = create(database_session, scope)
    verify_item_draft(database_session, first.item_id, scope)

    second = create(database_session, scope, expression="3+2")
    result = verify_item_draft(database_session, second.item_id, scope)

    assert result.status == ItemStatus.REJECTED
    assert result.verification_metadata["reason"] == "duplicate_problem"


def test_revision_mismatch(database_session, scope):
    item = create(database_session, scope)

    changed = replace(
        scope,
        curriculum_revision=scope.curriculum_revision + 1,
    )

    with pytest.raises(ItemScopeError):
        verify_item_draft(database_session, item.item_id, changed)

    assert item.status == ItemStatus.DRAFT


def test_unapproved_source_reference(database_session, scope):
    reference = SourceSegmentReference(
        source_id=uuid4(),
        segment_id="segment-1",
    )

    with pytest.raises(ItemScopeError):
        create(database_session, scope, references=(reference,))


def test_approved_source_reference(database_session, scope):
    reference = SourceSegmentReference(
        source_id=uuid4(),
        segment_id="segment-1",
    )

    scope = replace(
        scope,
        source_references=frozenset({reference}),
    )

    item = create(database_session, scope, references=(reference,))

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.VALIDATED
    assert result.source_references == [reference.model_dump(mode="json")]


def test_correct_rejected_draft(database_session, scope):
    item = create(database_session, scope, answer="6")
    verify_item_draft(database_session, item.item_id, scope)

    corrected = revise_item_draft(
        database_session,
        item.item_id,
        make_draft(scope),
        scope,
    )

    assert corrected.status == ItemStatus.DRAFT
    assert corrected.verification_metadata is None

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.VALIDATED
    assert result.item_id == item.item_id


def test_validated_item_immutable(database_session, scope):
    item = create(database_session, scope)
    verify_item_draft(database_session, item.item_id, scope)

    with pytest.raises(ItemStateError):
        revise_item_draft(
            database_session,
            item.item_id,
            make_draft(scope, expression="2+4", answer="6"),
            scope,
        )


def test_retirement(database_session, scope):
    item = create(database_session, scope)
    verify_item_draft(database_session, item.item_id, scope)

    signature = item.problem_signature

    retired = retire_item(database_session, item.item_id, scope)

    assert retired.status == ItemStatus.RETIRED
    assert retired.problem_signature == signature
    assert retired.retired_at is not None

    with pytest.raises(ItemStateError):
        verify_item_draft(database_session, item.item_id, scope)


def test_partial_mapping_admission(database_session, scope):
    scope = replace(scope, alignment_type="partial")

    item = create(database_session, scope)

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.VALIDATED
    assert result.verification_metadata["alignment_type"] == "partial"


def test_unreviewed_objective_admission_rejected(database_session, scope):
    scope = replace(
        scope,
        skill_id=None,
        alignment_type=None,
        classification_skill_code=None,
    )

    item = create(database_session, scope)

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.REJECTED
    assert result.verification_metadata["reason"] == "objective_policy_unavailable"


def test_reviewed_objective_without_skill(database_session, scope):
    scope = replace(
        scope,
        skill_id=None,
        alignment_type=None,
    )

    item = create(database_session, scope)

    result = verify_item_draft(database_session, item.item_id, scope)

    assert result.status == ItemStatus.VALIDATED
    assert result.skill_id is None
