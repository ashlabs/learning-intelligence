"""Curriculum readiness, approval, and publication services."""

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.generation.validation import CurriculumValidationError
from app.models.canonical_skill import CanonicalSkillStatus
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingStatus,
)
from app.models.learning_objective import MappingResolutionStatus
from app.models.skill_mapping import AlignmentType, MappingReviewStatus
from app.schemas.curriculum import CurriculumResponse, CurriculumRevisionRequest
from app.schemas.curriculum_publication import (
    CurriculumApprovalRequest,
    CurriculumReadinessIssue,
    CurriculumReadinessResponse,
    PublishedCurriculumResponse,
)
from app.services.canonical_skill import list_canonical_skills
from app.services.curriculum import CurriculumStateError, get_curriculum, validate_revision
from app.services.curriculum_structure import get_curriculum_structure, load_structure_entities
from app.services.prerequisite import get_prerequisite_graph, load_prerequisite_entities
from app.services.skill_mapping import get_curriculum_skill_mappings, load_skill_mapping_entities


def collect_readiness_issues(
    session: Session,
    curriculum: Curriculum,
) -> list[CurriculumReadinessIssue]:
    """Identify conditions preventing curriculum approval."""
    issues = []

    def add_issue(code, message, objective_ids=None):
        issues.append(
            CurriculumReadinessIssue(
                code=code,
                message=message,
                objective_ids=sorted(objective_ids or []),
            )
        )

    if curriculum.status not in {
        CurriculumStatus.DRAFT,
        CurriculumStatus.IN_REVIEW,
    }:
        add_issue(
            "INVALID_CURRICULUM_STATE",
            "Only draft or in-review curricula can be approved.",
        )

    active_job = session.scalar(
        select(CurriculumProcessingJob.job_id)
        .where(
            CurriculumProcessingJob.curriculum_id == curriculum.curriculum_id,
            CurriculumProcessingJob.status.in_(
                [ProcessingStatus.PENDING, ProcessingStatus.RUNNING]
            ),
        )
        .limit(1)
    )

    if active_job is not None:
        add_issue(
            "ACTIVE_PROCESSING_JOB",
            "Curriculum processing must be completed before approval.",
        )

    units, topics, objectives = load_structure_entities(session, curriculum.curriculum_id)

    if (
        not units
        or not topics
        or not objectives
        or set(units) != {topic.unit_id for topic in topics.values()}
        or set(topics) != {objective.topic_id for objective in objectives.values()}
    ):
        add_issue(
            "INCOMPLETE_STRUCTURE",
            "Every unit must contain topics and every topic must contain objectives.",
        )

    try:
        load_prerequisite_entities(session, set(objectives))

    except CurriculumValidationError as error:
        add_issue("INVALID_PREREQUISITE_GRAPH", str(error))

    unresolved = []
    unreviewed = []
    proposed = set()
    inconsistent = []
    retired = set()

    skills = {skill.skill_id: skill for skill in list_canonical_skills(session)}

    mappings_by_objective = defaultdict(list)

    mappings = load_skill_mapping_entities(session, set(objectives))

    for mapping in mappings.values():
        mappings_by_objective[mapping.objective_id].append(mapping)

        if mapping.review_status == MappingReviewStatus.PROPOSED:
            proposed.add(mapping.objective_id)

        if mapping.review_status == MappingReviewStatus.APPROVED:
            skill = skills.get(mapping.skill_id)

            if skill is None or skill.status != CanonicalSkillStatus.ACTIVE:
                retired.add(mapping.objective_id)

    for objective in objectives.values():
        objective_id = objective.objective_id
        status = objective.mapping_resolution_status

        if status not in {
            MappingResolutionStatus.MAPPED,
            MappingResolutionStatus.UNSUPPORTED,
        }:
            unresolved.append(objective_id)

        if (
            objective.mapping_reviewed_at is None
            or objective.mapping_reviewed_by_account_id is None
            or not objective.mapping_resolution_rationale
        ):
            unreviewed.append(objective_id)

        has_approved_alignment = any(
            mapping.review_status == MappingReviewStatus.APPROVED
            and mapping.alignment_type in {AlignmentType.DIRECT, AlignmentType.PARTIAL}
            for mapping in mappings_by_objective[objective_id]
        )

        if (status == MappingResolutionStatus.MAPPED) != has_approved_alignment:
            inconsistent.append(objective_id)

    if unresolved:
        add_issue(
            "UNRESOLVED_OBJECTIVES",
            "Pending or ambiguous objectives must be resolved.",
            unresolved,
        )

    if unreviewed:
        add_issue(
            "UNREVIEWED_OBJECTIVES",
            "Every objective requires a recorded human review.",
            unreviewed,
        )

    if proposed:
        add_issue(
            "UNREVIEWED_SKILL_MAPPINGS",
            "All proposed mappings must be approved or rejected.",
            proposed,
        )

    if inconsistent:
        add_issue(
            "INCONSISTENT_MAPPING_RESOLUTION",
            "Mapping resolutions do not match approved alignments.",
            inconsistent,
        )

    if retired:
        add_issue(
            "INACTIVE_CANONICAL_SKILLS",
            "Approved mappings must reference active canonical skills.",
            retired,
        )

    return issues


def get_curriculum_readiness(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumReadinessResponse:
    """Evaluate the current approval readiness of an owned curriculum."""
    curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

    issues = collect_readiness_issues(session, curriculum)

    return CurriculumReadinessResponse(
        curriculum_id=curriculum.curriculum_id,
        status=curriculum.status,
        draft_revision=curriculum.draft_revision,
        ready=not issues,
        issues=issues,
    )


class CurriculumReadinessError(CurriculumStateError):
    """The curriculum does not satisfy approval requirements."""

    def __init__(self, issues: list[CurriculumReadinessIssue]):
        super().__init__("Curriculum is not ready for approval")
        self.issues = issues


_ALLOWED_TRANSITIONS = {
    CurriculumStatus.IN_REVIEW: CurriculumStatus.DRAFT,
    CurriculumStatus.DRAFT: CurriculumStatus.IN_REVIEW,
    CurriculumStatus.APPROVED: CurriculumStatus.IN_REVIEW,
    CurriculumStatus.ARCHIVED: CurriculumStatus.APPROVED,
}


def _transition_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
    target_status: CurriculumStatus,
) -> Curriculum:
    """Apply a validated lifecycle transition atomically."""
    try:
        curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

        validate_revision(curriculum, expected_revision)

        required_status = _ALLOWED_TRANSITIONS[target_status]

        if curriculum.status != required_status:
            raise CurriculumStateError(
                f"Cannot transition from {curriculum.status} to {target_status}"
            )

        if curriculum.approved_at is not None and target_status != CurriculumStatus.ARCHIVED:
            raise CurriculumStateError("Previously approved curriculum cannot be modified")

        if target_status in {
            CurriculumStatus.IN_REVIEW,
            CurriculumStatus.APPROVED,
        }:
            issues = collect_readiness_issues(session, curriculum)

            if issues:
                raise CurriculumReadinessError(issues)

        curriculum.status = target_status

        if target_status in {
            CurriculumStatus.DRAFT,
            CurriculumStatus.IN_REVIEW,
        }:
            curriculum.draft_revision += 1

        if target_status == CurriculumStatus.APPROVED:
            curriculum.approved_at = datetime.now(UTC)
            curriculum.approved_by_account_id = account_id

        session.commit()
        session.refresh(curriculum)

        return curriculum

    except Exception:
        session.rollback()
        raise


def submit_curriculum_for_review(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
) -> Curriculum:
    """Freeze a ready draft for final review."""
    return _transition_curriculum(
        session,
        account_id,
        curriculum_id,
        request.expected_revision,
        CurriculumStatus.IN_REVIEW,
    )


def return_curriculum_to_draft(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
) -> Curriculum:
    """Return an unapproved curriculum for further editing."""
    return _transition_curriculum(
        session,
        account_id,
        curriculum_id,
        request.expected_revision,
        CurriculumStatus.DRAFT,
    )


def approve_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumApprovalRequest,
) -> Curriculum:
    """Approve and publish a reviewed curriculum."""
    return _transition_curriculum(
        session,
        account_id,
        curriculum_id,
        request.expected_revision,
        CurriculumStatus.APPROVED,
    )


def archive_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
) -> Curriculum:
    """Retire an approved curriculum without deleting its history."""
    return _transition_curriculum(
        session,
        account_id,
        curriculum_id,
        request.expected_revision,
        CurriculumStatus.ARCHIVED,
    )


def get_published_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> PublishedCurriculumResponse:
    """Retrieve an approved or archived curriculum."""
    curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

    if curriculum.status not in {
        CurriculumStatus.APPROVED,
        CurriculumStatus.ARCHIVED,
    }:
        raise CurriculumStateError("Curriculum has not been published")

    structure = get_curriculum_structure(session, account_id, curriculum_id)

    prerequisites = get_prerequisite_graph(session, account_id, curriculum_id)

    skill_mappings = get_curriculum_skill_mappings(session, account_id, curriculum_id)

    published_objectives = [
        objective.model_copy(
            update={
                "mappings": [
                    mapping
                    for mapping in objective.mappings
                    if mapping.review_status == MappingReviewStatus.APPROVED
                ]
            }
        )
        for objective in skill_mappings.objectives
    ]

    return PublishedCurriculumResponse(
        curriculum=CurriculumResponse.model_validate(curriculum),
        structure=structure,
        prerequisites=prerequisites,
        skill_mappings=skill_mappings.model_copy(update={"objectives": published_objectives}),
    )
