"""Selection and delivery of validated assessment items."""

from hashlib import sha256
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.integrations.assessment_context import ResolvedPresentationContext
from app.models.assessment_item import AssessmentItem, ItemStatus
from app.models.assessment_presentation import AssessmentPresentation
from app.schemas.assessment_item import SourceSegmentReference
from app.schemas.assessment_presentation import (
    AssessmentPresentationRequest,
    AssessmentPresentationResponse,
)
from app.services.item_admission import ResolvedAssessmentScope
from app.services.lifecycle import scope_has_been_deleted
from app.services.math_question import RenderedQuestion


class PresentationUnavailableError(ValueError):
    """No suitable validated question is available."""


class PresentationNotFoundError(ValueError):
    """Presentation does not exist within the authorized scope."""


def lock_learner(session: Session, learner_id: UUID) -> None:
    """Serialize assessment operations for the same learner."""
    key = int.from_bytes(
        sha256(learner_id.bytes).digest()[:8],
        byteorder="big",
        signed=True,
    )

    session.execute(select(func.pg_advisory_xact_lock(key)))


def select_item(
    session: Session,
    context: ResolvedPresentationContext,
    request: AssessmentPresentationRequest,
) -> AssessmentItem:
    scope = context.scope

    exposed_item = aliased(AssessmentItem)

    exposed_signatures = (
        select(exposed_item.problem_signature)
        .join(
            AssessmentPresentation,
            AssessmentPresentation.item_id == exposed_item.item_id,
        )
        .where(
            AssessmentPresentation.learner_id == context.learner_id,
            exposed_item.skill_id == scope.skill_id,
            exposed_item.problem_signature.is_not(None),
        )
    )

    if scope.skill_id is None:
        exposed_signatures = exposed_signatures.where(
            exposed_item.curriculum_id == scope.curriculum_id,
            exposed_item.objective_id == scope.objective_id,
        )

    query = (
        select(AssessmentItem)
        .where(
            AssessmentItem.curriculum_id == scope.curriculum_id,
            AssessmentItem.curriculum_revision == scope.curriculum_revision,
            AssessmentItem.objective_id == scope.objective_id,
            AssessmentItem.skill_id == scope.skill_id,
            AssessmentItem.difficulty == request.difficulty,
            AssessmentItem.status == ItemStatus.VALIDATED,
        )
        .order_by(
            AssessmentItem.created_at,
            AssessmentItem.item_id,
        )
        .limit(1)
        .with_for_update()
    )

    item = session.scalar(query.where(AssessmentItem.problem_signature.not_in(exposed_signatures)))

    if item is None and request.allow_repeat:
        item = session.scalar(query)

    if item is None:
        raise PresentationUnavailableError("No suitable validated question available")

    return item


def build_presentation_response(
    presentation: AssessmentPresentation,
    item: AssessmentItem,
    scope: ResolvedAssessmentScope,
) -> AssessmentPresentationResponse:
    metadata = item.verification_metadata or {}

    if (
        presentation.item_id != item.item_id
        or item.curriculum_id != scope.curriculum_id
        or item.curriculum_revision != scope.curriculum_revision
        or item.objective_id != scope.objective_id
        or item.skill_id != scope.skill_id
        or item.status not in {ItemStatus.VALIDATED, ItemStatus.RETIRED}
        or metadata.get("alignment_type") != scope.alignment_type
        or metadata.get("classification_skill_code") != scope.classification_skill_code
    ):
        raise PresentationUnavailableError("Presentation item unavailable")

    try:
        references = frozenset(
            SourceSegmentReference.model_validate(reference) for reference in item.source_references
        )

        question = RenderedQuestion.model_validate(item.question_content)

    except ValidationError:
        raise PresentationUnavailableError("Invalid stored question content") from None

    if not references <= scope.source_references:
        raise PresentationUnavailableError("Question source references unavailable")

    return AssessmentPresentationResponse(
        presentation_id=presentation.presentation_id,
        learner_id=presentation.learner_id,
        context_id=presentation.context_id,
        curriculum_association_id=presentation.curriculum_association_id,
        item_id=item.item_id,
        curriculum_id=item.curriculum_id,
        curriculum_revision=item.curriculum_revision,
        objective_id=item.objective_id,
        skill_id=item.skill_id,
        activity_type=presentation.activity_type,
        difficulty=item.difficulty,
        question_type=item.question_type,
        status=presentation.status,
        question_content=question,
        created_at=presentation.created_at,
        completed_at=presentation.completed_at,
    )


def create_presentation(
    session: Session,
    context: ResolvedPresentationContext,
    request: AssessmentPresentationRequest,
    account_id: UUID,
) -> AssessmentPresentationResponse:
    lock_learner(session, context.learner_id)

    if scope_has_been_deleted(
        session,
        context.learner_id,
        context.context_id,
    ):
        raise PresentationUnavailableError("Learner or learning context has been deleted")

    item = select_item(session, context, request)

    presentation = AssessmentPresentation(
        learner_id=context.learner_id,
        context_id=context.context_id,
        curriculum_association_id=context.association_id,
        requested_by_account_id=account_id,
        item_id=item.item_id,
        activity_type=request.activity_type,
    )

    session.add(presentation)
    session.flush()

    return build_presentation_response(
        presentation,
        item,
        context.scope,
    )


def load_presentation(
    session: Session,
    presentation_id: UUID,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    account_id: UUID,
) -> tuple[AssessmentPresentation, AssessmentItem]:
    result = session.execute(
        select(AssessmentPresentation, AssessmentItem)
        .join(
            AssessmentItem,
            AssessmentItem.item_id == AssessmentPresentation.item_id,
        )
        .where(
            AssessmentPresentation.presentation_id == presentation_id,
            AssessmentPresentation.learner_id == learner_id,
            AssessmentPresentation.context_id == context_id,
            AssessmentPresentation.curriculum_association_id == association_id,
            AssessmentPresentation.requested_by_account_id == account_id,
        )
    ).one_or_none()

    if result is None:
        raise PresentationNotFoundError("Assessment presentation not found")

    presentation, item = result

    return presentation, item
