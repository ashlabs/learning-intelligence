"""Retrieve and persist canonical skill mappings."""

from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.generation.skill_mapping import SkillMappingGenerationResult
from app.generation.skill_mapping_validation import validate_skill_mapping_batch
from app.generation.validation import CurriculumValidationError
from app.models.canonical_skill import CanonicalSkill, CanonicalSkillStatus
from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.models.learning_objective import LearningObjective, MappingResolutionStatus
from app.models.skill_mapping import (
    AlignmentType,
    MappingMethod,
    MappingReviewStatus,
    SkillMapping,
)
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas.skill_mapping import (
    CurriculumSkillMappingResponse,
    ObjectiveSkillMappingResponse,
    ObjectiveSkillMappingReview,
    SkillMappingResponse,
    SkillMappingSuggestion,
)
from app.schemas.skill_mapping_generation import SkillMappingGenerationOutput
from app.services.canonical_skill import list_canonical_skills
from app.services.curriculum import get_curriculum, validate_draft, validate_revision
from app.services.curriculum_structure import load_structure_entities
from app.services.processing_job import ProcessingConflictError
from app.services.skill_mapping_snapshot import (
    SkillMappingGenerationSnapshot,
    load_skill_mapping_snapshot,
)


def load_skill_mapping_entities(
    session: Session,
    objective_ids: set[UUID],
) -> dict[tuple[UUID, UUID], SkillMapping]:
    """Load existing mappings indexed by objective and skill."""

    if not objective_ids:
        return {}

    mappings = session.scalars(
        select(SkillMapping)
        .where(SkillMapping.objective_id.in_(objective_ids))
        .order_by(SkillMapping.objective_id, SkillMapping.skill_id)
    ).all()

    return {(mapping.objective_id, mapping.skill_id): mapping for mapping in mappings}


def current_skill_mapping_suggestions(
    job: CurriculumProcessingJob | None,
    units: dict[UUID, Unit],
    topics: dict[UUID, Topic],
    objectives: dict[UUID, LearningObjective],
    skills: dict[UUID, CanonicalSkill],
) -> dict[UUID, SkillMappingSuggestion]:
    """Retain suggestions when their actual objective and catalog inputs remain current."""
    if job is None or job.status != ProcessingStatus.SUCCEEDED or job.completed_at is None:
        return {}

    recorded = job.diagnostics.get("suggested_resolutions")
    recorded_skills = job.diagnostics.get("skill_identifiers")
    if not isinstance(recorded, dict) or not isinstance(recorded_skills, dict):
        return {}

    active_skills = [
        skill for skill in skills.values() if skill.status == CanonicalSkillStatus.ACTIVE
    ]
    if recorded_skills != {skill.skill_code: str(skill.skill_id) for skill in active_skills}:
        return {}
    if any(skill.updated_at > job.completed_at for skill in active_skills):
        return {}

    result = {}
    for objective in objectives.values():
        if (
            objective.mapping_resolution_status != MappingResolutionStatus.PENDING
            or objective.mapping_reviewed_at is not None
        ):
            continue

        topic = topics[objective.topic_id]
        unit = units[topic.unit_id]
        if max(objective.updated_at, topic.updated_at, unit.updated_at) > job.completed_at:
            continue

        suggestion = recorded.get(str(objective.objective_id))
        if suggestion is None:
            continue
        try:
            result[objective.objective_id] = SkillMappingSuggestion.model_validate(suggestion)
        except ValidationError:
            continue

    return result


def get_curriculum_skill_mappings(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumSkillMappingResponse:
    """Retrieve mappings and resolution status for every objective."""

    curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

    units, topics, objectives = load_structure_entities(session, curriculum_id)

    skills = {skill.skill_id: skill for skill in list_canonical_skills(session)}

    suggestions = {}
    if curriculum.status == CurriculumStatus.DRAFT:
        latest_successful_job = session.scalar(
            select(CurriculumProcessingJob)
            .where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type
                == ProcessingOperation.SKILL_MAPPING_GENERATION,
                CurriculumProcessingJob.status == ProcessingStatus.SUCCEEDED,
                CurriculumProcessingJob.completed_at.is_not(None),
            )
            .order_by(
                CurriculumProcessingJob.completed_at.desc(),
                CurriculumProcessingJob.job_id.desc(),
            )
            .limit(1)
        )
        suggestions = current_skill_mapping_suggestions(
            latest_successful_job, units, topics, objectives, skills
        )

    mappings = load_skill_mapping_entities(session, set(objectives))

    mappings_by_objective = {}

    for mapping in mappings.values():
        skill = skills[mapping.skill_id]

        mappings_by_objective.setdefault(mapping.objective_id, []).append(
            SkillMappingResponse(
                mapping_id=mapping.mapping_id,
                skill_id=mapping.skill_id,
                skill_code=skill.skill_code,
                skill_name=skill.name,
                skill_status=skill.status,
                alignment_type=mapping.alignment_type,
                rationale=mapping.rationale,
                mapping_method=mapping.mapping_method,
                review_status=mapping.review_status,
                reviewed_by_account_id=mapping.reviewed_by_account_id,
                reviewed_at=mapping.reviewed_at,
            )
        )

    ordered = sorted(
        objectives.values(),
        key=lambda objective: (
            units[topics[objective.topic_id].unit_id].sequence_order,
            topics[objective.topic_id].sequence_order,
            objective.sequence_order,
        ),
    )

    return CurriculumSkillMappingResponse(
        curriculum_id=curriculum.curriculum_id,
        draft_revision=curriculum.draft_revision,
        objectives=[
            ObjectiveSkillMappingResponse(
                objective_id=objective.objective_id,
                title=objective.title,
                resolution_status=objective.mapping_resolution_status,
                resolution_rationale=objective.mapping_resolution_rationale,
                reviewed_by_account_id=objective.mapping_reviewed_by_account_id,
                reviewed_at=objective.mapping_reviewed_at,
                mappings=mappings_by_objective.get(objective.objective_id, []),
                ai_suggestion=suggestions.get(objective.objective_id),
            )
            for objective in ordered
        ],
    )


def replace_skill_mapping_proposals(
    session: Session,
    curriculum: Curriculum,
    snapshot: SkillMappingGenerationSnapshot,
    result: SkillMappingGenerationResult,
    overwrite_existing: bool,
) -> dict:
    """Persist proposals within the caller's transaction."""

    validate_skill_mapping_batch(
        snapshot.generation_input,
        SkillMappingGenerationOutput(results=result.results),
    )

    current_snapshot = load_skill_mapping_snapshot(session, curriculum.curriculum_id)

    if current_snapshot != snapshot:
        raise ProcessingConflictError("Skill mapping generation input changed")

    existing = load_skill_mapping_entities(
        session,
        set(snapshot.objective_identifiers.values()),
    )

    if any(
        mapping.mapping_method != MappingMethod.AI_PROPOSED
        or mapping.review_status != MappingReviewStatus.PROPOSED
        or mapping.reviewed_at is not None
        or mapping.reviewed_by_account_id is not None
        for mapping in existing.values()
    ):
        raise ProcessingConflictError("Existing reviewed or manual mappings cannot be replaced")

    if existing and not overwrite_existing:
        raise ProcessingConflictError("Existing mapping proposals require overwrite confirmation")

    retained_pairs = set()

    for objective in result.results:
        objective_id = snapshot.objective_identifiers[objective.objective_id]

        for mapping in objective.mappings:
            skill_id = snapshot.skill_identifiers[mapping.skill_code]

            pair = (objective_id, skill_id)
            retained_pairs.add(pair)

            entity = existing.get(pair)

            if entity is None:
                entity = SkillMapping(
                    objective_id=objective_id,
                    skill_id=skill_id,
                )
                session.add(entity)

            entity.alignment_type = mapping.alignment_type
            entity.rationale = mapping.rationale
            entity.mapping_method = MappingMethod.AI_PROPOSED
            entity.review_status = MappingReviewStatus.PROPOSED
            entity.reviewed_by_account_id = None
            entity.reviewed_at = None

    for pair, entity in existing.items():
        if pair not in retained_pairs:
            session.delete(entity)

    session.flush()

    return {
        "mapping_count": len(retained_pairs),
        "inserted_count": len(retained_pairs - existing.keys()),
        "retained_count": len(retained_pairs & existing.keys()),
        "removed_count": len(existing.keys() - retained_pairs),
    }


class SkillMappingObjectiveNotFoundError(LookupError):
    """Learning objective does not belong to the curriculum."""


def validate_skill_mapping_review(
    request: ObjectiveSkillMappingReview,
    existing_skill_ids: set[UUID],
    skills: dict[UUID, CanonicalSkill],
) -> None:
    """Validate a complete objective mapping review."""

    submitted_ids = [mapping.skill_id for mapping in request.mappings]

    if len(submitted_ids) != len(set(submitted_ids)):
        raise CurriculumValidationError("Duplicate skill mappings")

    if not existing_skill_ids.issubset(submitted_ids):
        raise CurriculumValidationError("Existing mappings must be explicitly reviewed")

    for mapping in request.mappings:
        skill = skills.get(mapping.skill_id)

        if skill is None:
            raise CurriculumValidationError("Unknown canonical skill")

        if skill.status == CanonicalSkillStatus.RETIRED and (
            mapping.skill_id not in existing_skill_ids
            or mapping.review_status == MappingReviewStatus.APPROVED
        ):
            raise CurriculumValidationError("Cannot add or approve a mapping to a retired skill")

    has_approved_alignment = any(
        mapping.review_status == MappingReviewStatus.APPROVED
        and mapping.alignment_type
        in {
            AlignmentType.DIRECT,
            AlignmentType.PARTIAL,
        }
        for mapping in request.mappings
    )

    has_proposals = any(
        mapping.review_status == MappingReviewStatus.PROPOSED for mapping in request.mappings
    )

    if request.resolution_status == "mapped":
        if not has_approved_alignment:
            raise CurriculumValidationError(
                "Mapped objective requires approved direct or partial alignment"
            )

    elif has_approved_alignment:
        raise CurriculumValidationError(
            "Approved direct or partial alignment requires mapped resolution"
        )

    if request.resolution_status != "ambiguous" and has_proposals:
        raise CurriculumValidationError("Resolved objectives cannot contain unreviewed proposals")


def review_objective_skill_mappings(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    objective_id: UUID,
    request: ObjectiveSkillMappingReview,
) -> CurriculumSkillMappingResponse:
    """Review an objective and its canonical skill mappings atomically."""

    try:
        curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

        validate_draft(curriculum)
        validate_revision(curriculum, request.expected_revision)

        if curriculum.approved_at is not None:
            raise ProcessingConflictError("Previously approved curriculum cannot be modified")

        _, _, objectives = load_structure_entities(session, curriculum_id)

        objective = objectives.get(objective_id)

        if objective is None:
            raise SkillMappingObjectiveNotFoundError("Learning objective not found")

        existing = {
            mapping.skill_id: mapping
            for mapping in load_skill_mapping_entities(session, {objective_id}).values()
        }

        skills = {skill.skill_id: skill for skill in list_canonical_skills(session)}

        validate_skill_mapping_review(request, set(existing), skills)

        reviewed_at = datetime.now(UTC)

        for content in request.mappings:
            entity = existing.get(content.skill_id)

            if entity is None:
                entity = SkillMapping(
                    objective_id=objective_id,
                    skill_id=content.skill_id,
                )

                session.add(entity)
                changed = True
                review_changed = True

            else:
                changed = (
                    entity.alignment_type != content.alignment_type
                    or entity.rationale != content.rationale
                )

                review_changed = entity.review_status != content.review_status

            if changed:
                entity.mapping_method = MappingMethod.MANUAL

            entity.alignment_type = content.alignment_type
            entity.rationale = content.rationale
            entity.review_status = content.review_status

            if content.review_status == MappingReviewStatus.PROPOSED:
                entity.reviewed_by_account_id = None
                entity.reviewed_at = None

            elif changed or review_changed:
                entity.reviewed_by_account_id = account_id
                entity.reviewed_at = reviewed_at

        objective.mapping_resolution_status = MappingResolutionStatus(request.resolution_status)

        objective.mapping_resolution_rationale = request.resolution_rationale
        objective.mapping_reviewed_by_account_id = account_id
        objective.mapping_reviewed_at = reviewed_at

        curriculum.draft_revision += 1

        session.flush()

        response = get_curriculum_skill_mappings(session, account_id, curriculum_id)

        session.commit()

        return response

    except Exception:
        session.rollback()
        raise
