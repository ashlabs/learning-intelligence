from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.assessment_item import (
    AssessmentItem,
    ItemDifficulty,
    ItemOrigin,
    ItemQuestionType,
    ItemStatus,
)


def make_item(**overrides):
    values = {
        "curriculum_id": uuid4(),
        "curriculum_revision": 15,
        "objective_id": uuid4(),
        "skill_id": uuid4(),
        "origin": ItemOrigin.INSTRUCTOR_PROVIDED,
        "difficulty": ItemDifficulty.FOUNDATIONAL,
        "question_type": ItemQuestionType.NUMERIC,
        "created_by_account_id": uuid4(),
        "answer_specification": {
            "proposed_answer": {"value": "5"},
            "rules": {},
        },
        "verification_specification": {
            "problem_type": "arithmetic",
            "expression": "2+3",
        },
        "source_references": [],
    }

    values.update(overrides)

    return AssessmentItem(**values)


def make_validated_item(**overrides):
    values = {
        "status": ItemStatus.VALIDATED,
        "question_content": {"prompt": "Calculate 2 + 3."},
        "problem_signature": "a" * 64,
        "verification_metadata": {"reason": "answer_verified"},
        "validated_at": datetime.now(UTC),
    }

    values.update(overrides)

    return make_item(**values)


def test_draft_persistence(database_session):
    item = make_item()

    database_session.add(item)
    database_session.flush()
    database_session.refresh(item)

    assert item.item_id is not None
    assert item.status == ItemStatus.DRAFT
    assert item.created_at is not None
    assert item.question_content is None
    assert item.problem_signature is None
    assert item.verification_metadata is None


def test_rejected_candidate_persistence(database_session):
    item = make_item(
        status=ItemStatus.REJECTED,
        verification_metadata={"reason": "invalid_proposed_answer"},
    )

    database_session.add(item)
    database_session.flush()

    assert item.status == ItemStatus.REJECTED
    assert item.validated_at is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"curriculum_revision": -1},
        {"created_by_account_id": None},
        {"status": ItemStatus.VALIDATED},
        {"status": ItemStatus.REJECTED},
        {"status": ItemStatus.RETIRED},
    ],
)
def test_invalid_item_rejected(database_session, overrides):
    database_session.add(make_item(**overrides))

    with pytest.raises(IntegrityError):
        database_session.flush()


def test_duplicate_validated_signature(database_session):
    first = make_validated_item()

    database_session.add(first)
    database_session.flush()

    second = make_validated_item(
        curriculum_id=first.curriculum_id,
        curriculum_revision=first.curriculum_revision,
        objective_id=first.objective_id,
    )

    database_session.add(second)

    with pytest.raises(IntegrityError):
        database_session.flush()


def test_retired_item_preserves_signature(database_session):
    original = make_validated_item()

    database_session.add(original)
    database_session.flush()

    original.status = ItemStatus.RETIRED
    original.retired_at = datetime.now(UTC)

    database_session.flush()

    replacement = make_validated_item(
        curriculum_id=original.curriculum_id,
        curriculum_revision=original.curriculum_revision,
        objective_id=original.objective_id,
    )

    database_session.add(replacement)
    database_session.flush()

    assert original.status == ItemStatus.RETIRED
    assert original.problem_signature == replacement.problem_signature
    assert original.item_id != replacement.item_id
