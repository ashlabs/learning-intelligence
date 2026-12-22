from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assessment_item import ItemOrigin, ItemStatus
from app.models.assessment_presentation import (
    ActivityType,
    AssessmentPresentation,
    PresentationStatus,
)
from app.schemas.assessment_item import AssessmentItemDraft
from app.services.assessment_presentation import lock_learner
from app.services.item_admission import (
    ResolvedAssessmentScope,
    create_item_draft,
    verify_item_draft,
)


@pytest.fixture
def presentation(database_session):
    scope = ResolvedAssessmentScope(
        curriculum_id=uuid4(),
        curriculum_revision=15,
        objective_id=uuid4(),
        curriculum_status="approved",
        subject="Mathematics",
        skill_id=uuid4(),
        alignment_type="direct",
        classification_skill_code="MATH-003",
    )

    account_id = uuid4()

    draft = AssessmentItemDraft.model_validate(
        {
            "curriculum_id": scope.curriculum_id,
            "curriculum_revision": scope.curriculum_revision,
            "objective_id": scope.objective_id,
            "skill_id": scope.skill_id,
            "difficulty": "foundational",
            "candidate": {
                "question_type": "numeric",
                "problem": {
                    "problem_type": "arithmetic",
                    "expression": "4+3",
                },
                "proposed_answer": {"value": "7"},
            },
        }
    )

    item = create_item_draft(
        database_session,
        draft,
        scope,
        origin=ItemOrigin.INSTRUCTOR_PROVIDED,
        account_id=account_id,
    )

    item = verify_item_draft(database_session, item.item_id, scope)
    assert item.status == ItemStatus.VALIDATED

    result = AssessmentPresentation(
        learner_id=uuid4(),
        context_id=uuid4(),
        curriculum_association_id=uuid4(),
        requested_by_account_id=account_id,
        item_id=item.item_id,
        activity_type=ActivityType.PRACTICE,
    )

    database_session.add(result)
    database_session.flush()

    return result


def test_presentation_persistence(database_session, presentation):
    assert presentation.presentation_id is not None
    assert presentation.status == PresentationStatus.ACTIVE
    assert presentation.created_at is not None
    assert presentation.completed_at is None

    restored = database_session.get(
        AssessmentPresentation,
        presentation.presentation_id,
    )

    assert restored.item_id == presentation.item_id


def test_presentation_completion(database_session, presentation):
    presentation.status = PresentationStatus.COMPLETED
    presentation.completed_at = presentation.created_at

    database_session.flush()


def test_completion_requires_timestamp(database_session, presentation):
    presentation.status = PresentationStatus.COMPLETED

    with pytest.raises(IntegrityError):
        database_session.flush()


def test_presentation_requires_existing_item(
    database_session,
    presentation,
):
    presentation.item_id = uuid4()

    with pytest.raises(IntegrityError):
        database_session.flush()


def test_learner_lock_serialization(integration_engine):
    learner_id = uuid4()

    key = int.from_bytes(
        sha256(learner_id.bytes).digest()[:8],
        byteorder="big",
        signed=True,
    )

    with Session(integration_engine) as first, Session(integration_engine) as second:
        lock_learner(first, learner_id)

        assert second.scalar(select(func.pg_try_advisory_xact_lock(key))) is False

        first.rollback()

        assert second.scalar(select(func.pg_try_advisory_xact_lock(key))) is True
