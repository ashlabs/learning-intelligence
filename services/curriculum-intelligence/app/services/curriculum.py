"""Curriculum persistence and ownership enforcement."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.curriculum import Curriculum, CurriculumStatus
from app.models.curriculum_association import CurriculumAssociation
from app.models.curriculum_processing_job import CurriculumProcessingJob
from app.models.curriculum_source import CurriculumSource
from app.models.unit import Unit
from app.schemas.curriculum import CurriculumCreate, CurriculumUpdate


class CurriculumNotFoundError(Exception):
    """The curriculum does not exist or is not accessible."""


class CurriculumStateError(Exception):
    """The requested operation is incompatible with curriculum state."""


class CurriculumRevisionError(Exception):
    """The supplied revision does not match the current revision."""


def create_curriculum(
    session: Session,
    account_id: UUID,
    request: CurriculumCreate,
) -> Curriculum:
    """Create a curriculum owned by the authenticated account."""
    curriculum = Curriculum(
        **request.model_dump(),
        created_by_account_id=account_id,
        status=CurriculumStatus.DRAFT,
        draft_revision=0,
    )

    session.add(curriculum)
    session.commit()
    session.refresh(curriculum)

    return curriculum


def get_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    *,
    lock: bool = False,
) -> Curriculum:
    """Retrieve a curriculum accessible to its owner."""
    statement = select(Curriculum).where(
        Curriculum.curriculum_id == curriculum_id,
        Curriculum.created_by_account_id == account_id,
    )

    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)

    curriculum = session.scalar(statement)

    if curriculum is None:
        raise CurriculumNotFoundError("Curriculum not found")

    return curriculum


def list_curricula(
    session: Session,
    account_id: UUID,
    curriculum_status: CurriculumStatus | None = None,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Curriculum], int]:
    """Retrieve a paginated collection of owned curricula."""
    conditions = [Curriculum.created_by_account_id == account_id]

    if curriculum_status is not None:
        conditions.append(Curriculum.status == curriculum_status)

    total = session.scalar(select(func.count()).select_from(Curriculum).where(*conditions))

    statement = (
        select(Curriculum)
        .where(*conditions)
        .order_by(
            Curriculum.created_at.desc(),
            Curriculum.curriculum_id,
        )
        .limit(limit)
        .offset(offset)
    )

    return list(session.scalars(statement).all()), total or 0


def validate_draft(curriculum: Curriculum) -> None:
    """Ensure that curriculum content can be modified."""
    if curriculum.status != CurriculumStatus.DRAFT:
        raise CurriculumStateError("Only draft curricula can be modified")


def validate_revision(
    curriculum: Curriculum,
    expected_revision: int,
) -> None:
    """Reject operations based on an outdated revision."""
    if curriculum.draft_revision != expected_revision:
        raise CurriculumRevisionError("Curriculum revision does not match")


def update_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumUpdate,
) -> Curriculum:
    """Update draft metadata using optimistic revision validation."""
    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(
            curriculum,
            request.expected_revision,
        )

        updates = request.model_dump(
            exclude_unset=True,
            exclude={"expected_revision"},
        )

        changed = False

        for attribute, value in updates.items():
            if getattr(curriculum, attribute) != value:
                setattr(curriculum, attribute, value)
                changed = True

        if changed:
            curriculum.draft_revision += 1

        session.commit()
        session.refresh(curriculum)

        return curriculum

    except Exception:
        session.rollback()
        raise


def delete_curriculum(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    expected_revision: int,
) -> None:
    """Delete an empty draft without historical dependencies."""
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
            raise CurriculumStateError("Previously approved curricula cannot be deleted")

        dependent_models = (
            CurriculumSource,
            CurriculumAssociation,
            CurriculumProcessingJob,
            Unit,
        )

        for model in dependent_models:
            dependency = session.scalar(
                select(model.curriculum_id).where(model.curriculum_id == curriculum_id).limit(1)
            )

            if dependency is not None:
                raise CurriculumStateError(
                    "Curriculum contains dependent records and cannot be deleted"
                )

        session.delete(curriculum)
        session.commit()

    except Exception:
        session.rollback()
        raise
