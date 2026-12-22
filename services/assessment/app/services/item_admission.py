"""Shared assessment item admission and lifecycle management."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assessment_item import (
    AssessmentItem,
    ItemOrigin,
    ItemQuestionType,
    ItemStatus,
)
from app.schemas.assessment_item import (
    AssessmentItemDraft,
    SourceSegmentReference,
)
from app.schemas.math_item import MathItemCandidate
from app.services.answer_access import initialize_answer_tracking
from app.services.math_difficulty import (
    DifficultyError,
    classify_math_difficulty,
)
from app.services.math_problem_solver import MathProblemError
from app.services.math_question import (
    math_problem_signature,
    render_math_question,
)
from app.services.math_verification import MathVerificationEngine


class ItemAdmissionError(ValueError):
    """Assessment item operation failed."""


class ItemScopeError(ItemAdmissionError):
    """Item scope is inconsistent or unauthorized."""


class ItemStateError(ItemAdmissionError):
    """Item lifecycle transition is not permitted."""


class ItemNotFoundError(ItemAdmissionError):
    """Assessment item does not exist."""


@dataclass(frozen=True, slots=True)
class ResolvedAssessmentScope:
    """Internal scope obtained from authoritative services."""

    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    curriculum_status: str
    subject: str
    skill_id: UUID | None
    alignment_type: Literal["direct", "partial"] | None
    classification_skill_code: str | None

    source_references: frozenset[SourceSegmentReference] = frozenset()


def _check_scope(
    reference: AssessmentItemDraft | AssessmentItem,
    scope: ResolvedAssessmentScope,
) -> None:
    if (
        scope.curriculum_status != "approved"
        or scope.subject.casefold() != "mathematics"
        or reference.curriculum_id != scope.curriculum_id
        or reference.curriculum_revision != scope.curriculum_revision
        or reference.objective_id != scope.objective_id
        or reference.skill_id != scope.skill_id
    ):
        raise ItemScopeError("Invalid published assessment scope")

    if scope.skill_id is not None:
        if (
            scope.alignment_type not in {"direct", "partial"}
            or scope.classification_skill_code is None
        ):
            raise ItemScopeError("Invalid canonical skill mapping")

    elif scope.alignment_type is not None:
        raise ItemScopeError("Unexpected canonical skill alignment")

    references = frozenset(
        SourceSegmentReference.model_validate(value) for value in reference.source_references
    )

    if not references <= scope.source_references:
        raise ItemScopeError("Unapproved source reference")


def _set_candidate(
    item: AssessmentItem,
    draft: AssessmentItemDraft,
) -> None:
    candidate = draft.candidate

    item.question_type = ItemQuestionType(candidate.question_type)
    item.difficulty = draft.difficulty

    item.verification_specification = candidate.problem.model_dump(mode="json")

    item.answer_specification = candidate.model_dump(
        mode="json",
        exclude={"question_type", "problem"},
    )

    item.source_references = [
        reference.model_dump(mode="json") for reference in draft.source_references
    ]

    item.status = ItemStatus.DRAFT
    item.verification_metadata = None


def load_item_candidate(item: AssessmentItem) -> MathItemCandidate:
    payload = dict(item.answer_specification)

    if {"question_type", "problem"} & payload.keys():
        raise ValueError("Invalid stored answer specification")

    payload["question_type"] = item.question_type.value
    payload["problem"] = item.verification_specification

    return MathItemCandidate.model_validate(payload)


def _locked_item(session: Session, item_id: UUID) -> AssessmentItem:
    item = session.scalar(
        select(AssessmentItem)
        .where(AssessmentItem.item_id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if item is None:
        raise ItemNotFoundError("Assessment item not found")

    return item


def create_item_draft(
    session: Session,
    draft: AssessmentItemDraft,
    scope: ResolvedAssessmentScope,
    *,
    origin: ItemOrigin,
    account_id: UUID | None,
    generation_metadata: dict | None = None,
) -> AssessmentItem:
    _check_scope(draft, scope)

    if origin == ItemOrigin.INSTRUCTOR_PROVIDED and account_id is None:
        raise ItemScopeError("Authorized author required")

    item = AssessmentItem(
        curriculum_id=draft.curriculum_id,
        curriculum_revision=draft.curriculum_revision,
        objective_id=draft.objective_id,
        skill_id=draft.skill_id,
        origin=origin,
        created_by_account_id=account_id,
        generation_metadata=generation_metadata,
    )

    _set_candidate(item, draft)

    session.add(item)
    session.flush()

    initialize_answer_tracking(session, item)

    return item


def revise_item_draft(
    session: Session,
    item_id: UUID,
    draft: AssessmentItemDraft,
    scope: ResolvedAssessmentScope,
) -> AssessmentItem:
    item = _locked_item(session, item_id)

    _check_scope(item, scope)
    _check_scope(draft, scope)

    if item.status not in {ItemStatus.DRAFT, ItemStatus.REJECTED}:
        raise ItemStateError("Validated or retired items cannot be edited")

    _set_candidate(item, draft)
    session.flush()

    return item


def _reject(
    session: Session,
    item: AssessmentItem,
    reason: str,
    **metadata,
) -> AssessmentItem:
    item.status = ItemStatus.REJECTED

    item.verification_metadata = {
        "status": "rejected",
        "reason": reason,
        "engine": "math-verification-v1",
        **metadata,
    }

    session.flush()

    return item


def verify_item_draft(
    session: Session,
    item_id: UUID,
    scope: ResolvedAssessmentScope,
) -> AssessmentItem:
    item = _locked_item(session, item_id)

    _check_scope(item, scope)

    if item.status == ItemStatus.VALIDATED:
        return item

    if item.status == ItemStatus.RETIRED:
        raise ItemStateError("Retired items cannot be validated")

    if scope.classification_skill_code is None:
        return _reject(session, item, "objective_policy_unavailable")

    try:
        candidate = load_item_candidate(item)
    except ValidationError, ValueError:
        return _reject(session, item, "invalid_candidate")

    verification = MathVerificationEngine().verify_item(candidate)

    if verification.status != "validated":
        return _reject(session, item, verification.reason)

    try:
        difficulty = classify_math_difficulty(
            candidate,
            scope.classification_skill_code,
        )
    except DifficultyError:
        return _reject(session, item, "incompatible_skill_policy")

    if difficulty != item.difficulty:
        return _reject(
            session,
            item,
            "difficulty_mismatch",
            classified_difficulty=difficulty.value,
        )

    try:
        signature = math_problem_signature(candidate.problem)
        question = render_math_question(candidate)
    except MathProblemError:
        return _reject(session, item, "question_rendering_failed")

    duplicate = session.scalar(
        select(AssessmentItem.item_id)
        .where(
            AssessmentItem.curriculum_id == item.curriculum_id,
            AssessmentItem.curriculum_revision == item.curriculum_revision,
            AssessmentItem.objective_id == item.objective_id,
            AssessmentItem.problem_signature == signature,
            AssessmentItem.status == ItemStatus.VALIDATED,
        )
        .limit(1)
    )

    if duplicate is not None:
        return _reject(session, item, "duplicate_problem")

    try:
        with session.begin_nested():
            item.status = ItemStatus.VALIDATED
            item.question_content = question.model_dump(mode="json")
            item.problem_signature = signature
            item.validated_at = datetime.now(UTC)

            item.verification_metadata = {
                "status": "validated",
                "reason": verification.reason,
                "engine": "math-verification-v1",
                "classified_difficulty": difficulty.value,
                "classification_skill_code": scope.classification_skill_code,
                "alignment_type": scope.alignment_type,
            }

            session.flush()

    except IntegrityError as exc:
        constraint = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "uq_assessment_items_validated_signature":
            raise

        return _reject(session, item, "duplicate_problem")

    return item


def retire_item(
    session: Session,
    item_id: UUID,
    scope: ResolvedAssessmentScope,
) -> AssessmentItem:
    item = _locked_item(session, item_id)

    _check_scope(item, scope)

    if item.status == ItemStatus.RETIRED:
        return item

    if item.status != ItemStatus.VALIDATED:
        raise ItemStateError("Only validated items can be retired")

    item.status = ItemStatus.RETIRED
    item.retired_at = datetime.now(UTC)

    session.flush()

    return item
