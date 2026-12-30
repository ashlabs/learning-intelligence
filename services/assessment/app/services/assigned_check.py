"""Derive formative check results from immutable, independently graded attempts."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    PublishedCurriculumReference,
    resolve_published_context,
)
from app.models.assigned_check import AssignedCheck
from app.models.assessment_attempt import AssessmentAttempt, AssistanceStatus, EvidenceStatus, GradingStatus
from app.models.assessment_item import AssessmentItem, ItemDifficulty
from app.models.assessment_presentation import ActivityType, AssessmentPresentation
from app.schemas.assigned_check import AssignedCheckResponse, CheckTarget, CheckTargetResult


def select_check_targets(published: PublishedCurriculumReference) -> list[CheckTarget]:
    """One target per canonical skill; direct alignment takes priority."""
    curriculum = published.curriculum
    objectives = [
        objective for unit in published.structure.units
        for topic in unit.topics for objective in topic.objectives
    ]
    mapping_index = {mapping.objective_id: mapping for mapping in published.skill_mappings.objectives}
    if (
        len({o.objective_id for o in objectives}) != len(objectives)
        or len(mapping_index) != len(published.skill_mappings.objectives)
        or set(mapping_index) != {o.objective_id for o in objectives}
    ):
        raise CurriculumIntegrationError(503, "Inconsistent published objective mappings")
    targets: dict[UUID, CheckTarget] = {}
    for alignment in ("direct", "partial"):
        for objective in objectives:
            resolution = mapping_index[objective.objective_id]
            if resolution.resolution_status != "mapped":
                continue
            for mapping in resolution.mappings:
                if (
                    mapping.skill_id in targets
                    or mapping.alignment_type != alignment
                    or mapping.review_status != "approved"
                    or mapping.skill_status != "active"
                ):
                    continue
                resolved = resolve_published_context(
                    published, curriculum_id=curriculum.curriculum_id,
                    curriculum_revision=curriculum.draft_revision,
                    objective_id=objective.objective_id, skill_id=mapping.skill_id,
                )
                if resolved.scope.alignment_type != alignment:
                    raise CurriculumIntegrationError(503, "Inconsistent skill alignment")
                targets[mapping.skill_id] = CheckTarget(
                    objective_id=objective.objective_id, objective_title=objective.title,
                    skill_id=mapping.skill_id, skill_code=mapping.skill_code, alignment=alignment,
                )
    if not targets:
        raise CurriculumIntegrationError(422, "No supported assessment targets")
    return list(targets.values())


def target_results(
    targets: list[CheckTarget],
    attempts: Iterable[tuple[UUID, UUID, bool, bool]],
) -> list[CheckTargetResult]:
    """Retain the first qualifying response per exact target, never the best score."""
    first = {}
    for objective_id, skill_id, correct, evidence_pending in attempts:
        first.setdefault((objective_id, skill_id), (correct, evidence_pending))
    results = []
    for target in targets:
        result = first.get((target.objective_id, target.skill_id))
        outcome = "unassessed" if result is None else "correct" if result[0] else "incorrect"
        results.append(CheckTargetResult(
            **target.model_dump(), outcome=outcome,
            evidence_pending=result[1] if result is not None else False,
        ))
    return results


def summarize_check(session: Session, check: AssignedCheck, current_revision: int) -> AssignedCheckResponse:
    targets = [CheckTarget.model_validate(target) for target in check.targets]
    statement = (
        select(
            AssessmentItem.objective_id, AssessmentItem.skill_id,
            AssessmentAttempt.is_correct, AssessmentAttempt.evidence_status,
        )
        .select_from(AssessmentAttempt)
        .join(AssessmentPresentation, AssessmentPresentation.presentation_id == AssessmentAttempt.presentation_id)
        .join(AssessmentItem, AssessmentItem.item_id == AssessmentPresentation.item_id)
        .where(
            AssessmentPresentation.learner_id == check.learner_id,
            AssessmentPresentation.context_id == check.context_id,
            AssessmentPresentation.curriculum_association_id == check.curriculum_association_id,
            AssessmentPresentation.activity_type == ActivityType.DIAGNOSTIC,
            AssessmentPresentation.created_at >= check.assigned_at,
            AssessmentAttempt.learner_id == check.learner_id,
            AssessmentAttempt.context_id == check.context_id,
            AssessmentAttempt.curriculum_association_id == check.curriculum_association_id,
            AssessmentAttempt.item_id == AssessmentItem.item_id,
            AssessmentAttempt.activity_type == ActivityType.DIAGNOSTIC,
            AssessmentAttempt.grading_status == GradingStatus.VERIFIED,
            AssessmentAttempt.assistance_status == AssistanceStatus.INDEPENDENT,
            AssessmentAttempt.submitted_at >= check.assigned_at,
            AssessmentItem.curriculum_id == check.curriculum_id,
            AssessmentItem.curriculum_revision == check.curriculum_revision,
            AssessmentItem.difficulty == ItemDifficulty.STANDARD,
            AssessmentItem.skill_id.in_([target.skill_id for target in targets]),
        )
        .order_by(AssessmentAttempt.submitted_at, AssessmentAttempt.assessment_attempt_id)
    )
    if check.closed_at is not None:
        statement = statement.where(AssessmentAttempt.submitted_at <= check.closed_at)
    rows = session.execute(statement)
    results = target_results(
        targets,
        ((objective, skill, correct, evidence == EvidenceStatus.PENDING)
         for objective, skill, correct, evidence in rows if correct is not None and skill is not None),
    )
    return AssignedCheckResponse(
        check_id=check.check_id, title=check.title, curriculum_revision=check.curriculum_revision,
        assigned_at=check.assigned_at, closed_at=check.closed_at,
        current_revision=check.curriculum_revision == current_revision,
        checked=sum(result.outcome != "unassessed" for result in results),
        correct=sum(result.outcome == "correct" for result in results),
        targets=results,
    )
