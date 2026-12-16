"""Scheduling of curriculum document processing jobs."""

from uuid import UUID

from sqlalchemy import (
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.models.canonical_skill import (
    CanonicalSkill,
    CanonicalSkillStatus,
)
from app.models.curriculum_processing_job import (
    CurriculumProcessingJob,
    ProcessingOperation,
    ProcessingStatus,
)
from app.models.curriculum_source import (
    CurriculumSource,
    ExtractionStatus,
)
from app.models.learning_objective import LearningObjective, MappingResolutionStatus
from app.models.prerequisite import Prerequisite
from app.models.skill_mapping import (
    MappingMethod,
    MappingReviewStatus,
    SkillMapping,
)
from app.models.topic import Topic
from app.models.unit import Unit
from app.services.curriculum import (
    get_curriculum,
    validate_draft,
    validate_revision,
)
from app.services.curriculum_source import SourceNotFoundError


class ProcessingConflictError(Exception):
    """The requested processing operation cannot be scheduled."""


def schedule_extraction(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    source_id: UUID,
    expected_revision: int,
) -> CurriculumProcessingJob:
    """Schedule extraction of an uploaded curriculum document."""
    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        source = session.scalar(
            select(CurriculumSource).where(
                CurriculumSource.curriculum_id == curriculum_id,
                CurriculumSource.source_id == source_id,
            )
        )

        if source is None:
            raise SourceNotFoundError("Curriculum source not found")

        existing = session.scalar(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.source_id == source_id,
                CurriculumProcessingJob.operation_type == ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [
                        ProcessingStatus.PENDING,
                        ProcessingStatus.RUNNING,
                    ]
                ),
            )
        )

        if existing is not None:
            return existing

        if source.extraction_status == ExtractionStatus.EXTRACTED:
            raise ProcessingConflictError("Document has already been extracted")

        source.extraction_status = ExtractionStatus.PENDING
        source.extraction_error = None

        job = CurriculumProcessingJob(
            curriculum_id=curriculum_id,
            source_id=source_id,
            operation_type=ProcessingOperation.TEXT_EXTRACTION,
            status=ProcessingStatus.PENDING,
            input_revision=curriculum.draft_revision,
        )

        session.add(job)
        session.commit()

        return job

    except Exception:
        session.rollback()
        raise


def schedule_structure_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
    overwrite_existing: bool = False,
) -> CurriculumProcessingJob:
    """Schedule generation of a reviewable curriculum structure."""

    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        active_job = session.scalar(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type != ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [
                        ProcessingStatus.PENDING,
                        ProcessingStatus.RUNNING,
                    ]
                ),
            )
        )

        if active_job is not None:
            if (
                active_job.operation_type == ProcessingOperation.STRUCTURE_GENERATION
                and active_job.input_revision == expected_revision
                and active_job.diagnostics.get("overwrite_existing", False) == overwrite_existing
            ):
                session.commit()
                return active_job

            raise ProcessingConflictError("Another generation job is already active")

        sources = session.scalars(
            select(CurriculumSource).where(CurriculumSource.curriculum_id == curriculum_id)
        ).all()

        if not sources:
            raise ProcessingConflictError("No curriculum sources available")

        if any(
            source.extraction_status != ExtractionStatus.EXTRACTED or not source.extraction_segments
            for source in sources
        ):
            raise ProcessingConflictError("All curriculum sources must be successfully extracted")

        active_extraction = session.scalar(
            select(CurriculumProcessingJob.job_id)
            .where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type == ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [
                        ProcessingStatus.PENDING,
                        ProcessingStatus.RUNNING,
                    ]
                ),
            )
            .limit(1)
        )

        if active_extraction is not None:
            raise ProcessingConflictError("Document extraction is still active")

        existing_unit = session.scalar(
            select(Unit.unit_id).where(Unit.curriculum_id == curriculum_id).limit(1)
        )

        if existing_unit is not None and not overwrite_existing:
            raise ProcessingConflictError(
                "Curriculum structure already exists; explicit overwrite confirmation is required"
            )

        job = CurriculumProcessingJob(
            curriculum_id=curriculum_id,
            source_id=None,
            operation_type=ProcessingOperation.STRUCTURE_GENERATION,
            status=ProcessingStatus.PENDING,
            input_revision=curriculum.draft_revision,
            diagnostics={
                "overwrite_existing": overwrite_existing,
                "source_count": len(sources),
            },
        )

        session.add(job)
        session.commit()

        return job

    except Exception:
        session.rollback()
        raise


def get_latest_structure_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumProcessingJob | None:
    """Retrieve the latest structure generation job."""

    get_curriculum(session, account_id, curriculum_id)

    return session.scalar(
        select(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.curriculum_id == curriculum_id,
            CurriculumProcessingJob.operation_type == ProcessingOperation.STRUCTURE_GENERATION,
        )
        .order_by(
            CurriculumProcessingJob.created_at.desc(),
            CurriculumProcessingJob.job_id.desc(),
        )
        .limit(1)
    )


def schedule_prerequisite_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
    overwrite_existing: bool = False,
) -> CurriculumProcessingJob:
    """Schedule generation of curriculum prerequisites."""

    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        if curriculum.approved_at is not None:
            raise ProcessingConflictError("Previously approved curriculum cannot be modified")

        active_job = session.scalar(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type != ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [ProcessingStatus.PENDING, ProcessingStatus.RUNNING]
                ),
            )
        )

        if active_job is not None:
            if (
                active_job.operation_type == ProcessingOperation.PREREQUISITE_GENERATION
                and active_job.input_revision == expected_revision
                and active_job.diagnostics.get("overwrite_existing", False) == overwrite_existing
            ):
                session.commit()
                return active_job

            raise ProcessingConflictError("Another generation job is already active")

        objective_ids = list(
            session.scalars(
                select(LearningObjective.objective_id)
                .join(Topic, LearningObjective.topic_id == Topic.topic_id)
                .join(Unit, Topic.unit_id == Unit.unit_id)
                .where(Unit.curriculum_id == curriculum_id)
            )
        )

        if not objective_ids:
            raise ProcessingConflictError("Curriculum has no learning objectives")

        sources = session.scalars(
            select(CurriculumSource).where(CurriculumSource.curriculum_id == curriculum_id)
        ).all()

        if not sources or any(
            source.extraction_status != ExtractionStatus.EXTRACTED or not source.extraction_segments
            for source in sources
        ):
            raise ProcessingConflictError("All curriculum sources must be successfully extracted")

        active_extraction = session.scalar(
            select(CurriculumProcessingJob.job_id)
            .where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type == ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [ProcessingStatus.PENDING, ProcessingStatus.RUNNING]
                ),
            )
            .limit(1)
        )

        if active_extraction is not None:
            raise ProcessingConflictError("Document extraction is still active")

        existing = session.scalar(
            select(Prerequisite.prerequisite_id)
            .where(
                or_(
                    Prerequisite.objective_id.in_(objective_ids),
                    Prerequisite.prerequisite_objective_id.in_(objective_ids),
                )
            )
            .limit(1)
        )

        if existing is not None and not overwrite_existing:
            raise ProcessingConflictError("Existing prerequisites require overwrite confirmation")

        job = CurriculumProcessingJob(
            curriculum_id=curriculum_id,
            source_id=None,
            operation_type=ProcessingOperation.PREREQUISITE_GENERATION,
            status=ProcessingStatus.PENDING,
            input_revision=curriculum.draft_revision,
            diagnostics={
                "overwrite_existing": overwrite_existing,
                "objective_count": len(objective_ids),
            },
        )

        session.add(job)
        session.commit()

        return job

    except Exception:
        session.rollback()
        raise


def get_latest_prerequisite_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumProcessingJob | None:
    """Retrieve the latest prerequisite generation job."""

    get_curriculum(session, account_id, curriculum_id)

    return session.scalar(
        select(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.curriculum_id == curriculum_id,
            CurriculumProcessingJob.operation_type == ProcessingOperation.PREREQUISITE_GENERATION,
        )
        .order_by(
            CurriculumProcessingJob.created_at.desc(),
            CurriculumProcessingJob.job_id.desc(),
        )
        .limit(1)
    )


def schedule_skill_mapping_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
    overwrite_existing: bool = False,
) -> CurriculumProcessingJob:
    """Schedule canonical skill mapping for pending objectives."""

    try:
        curriculum = get_curriculum(session, account_id, curriculum_id, lock=True)

        validate_draft(curriculum)
        validate_revision(curriculum, expected_revision)

        if curriculum.approved_at is not None:
            raise ProcessingConflictError("Previously approved curriculum cannot be modified")

        active_job = session.scalar(
            select(CurriculumProcessingJob).where(
                CurriculumProcessingJob.curriculum_id == curriculum_id,
                CurriculumProcessingJob.operation_type != ProcessingOperation.TEXT_EXTRACTION,
                CurriculumProcessingJob.status.in_(
                    [ProcessingStatus.PENDING, ProcessingStatus.RUNNING]
                ),
            )
        )

        if active_job is not None:
            if (
                active_job.operation_type == ProcessingOperation.SKILL_MAPPING_GENERATION
                and active_job.input_revision == expected_revision
                and active_job.diagnostics.get("overwrite_existing", False) == overwrite_existing
            ):
                session.commit()
                return active_job

            raise ProcessingConflictError("Another generation job is already active")

        objective_ids = list(
            session.scalars(
                select(LearningObjective.objective_id)
                .join(Topic, LearningObjective.topic_id == Topic.topic_id)
                .join(Unit, Topic.unit_id == Unit.unit_id)
                .where(
                    Unit.curriculum_id == curriculum_id,
                    LearningObjective.mapping_resolution_status == MappingResolutionStatus.PENDING,
                )
            )
        )

        if not objective_ids:
            raise ProcessingConflictError("Curriculum has no pending learning objectives")

        active_skill = session.scalar(
            select(CanonicalSkill.skill_id)
            .where(CanonicalSkill.status == CanonicalSkillStatus.ACTIVE)
            .limit(1)
        )

        if active_skill is None:
            raise ProcessingConflictError("No active canonical skills available")

        existing = session.scalars(
            select(SkillMapping).where(SkillMapping.objective_id.in_(objective_ids))
        ).all()

        if any(
            mapping.mapping_method != MappingMethod.AI_PROPOSED
            or mapping.review_status != MappingReviewStatus.PROPOSED
            or mapping.reviewed_at is not None
            or mapping.reviewed_by_account_id is not None
            for mapping in existing
        ):
            raise ProcessingConflictError("Existing reviewed or manual mappings cannot be replaced")

        if existing and not overwrite_existing:
            raise ProcessingConflictError(
                "Existing mapping proposals require overwrite confirmation"
            )

        job = CurriculumProcessingJob(
            curriculum_id=curriculum_id,
            source_id=None,
            operation_type=ProcessingOperation.SKILL_MAPPING_GENERATION,
            status=ProcessingStatus.PENDING,
            input_revision=curriculum.draft_revision,
            diagnostics={
                "overwrite_existing": overwrite_existing,
                "objective_count": len(objective_ids),
            },
        )

        session.add(job)
        session.commit()

        return job

    except Exception:
        session.rollback()
        raise


def get_latest_skill_mapping_generation(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumProcessingJob | None:
    """Retrieve the latest skill mapping generation job."""

    get_curriculum(session, account_id, curriculum_id)

    return session.scalar(
        select(CurriculumProcessingJob)
        .where(
            CurriculumProcessingJob.curriculum_id == curriculum_id,
            CurriculumProcessingJob.operation_type == ProcessingOperation.SKILL_MAPPING_GENERATION,
        )
        .order_by(
            CurriculumProcessingJob.created_at.desc(),
            CurriculumProcessingJob.job_id.desc(),
        )
        .limit(1)
    )
