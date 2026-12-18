"""Atomic recording of verified learning interactions."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import blake2b
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.models.learning_interaction import (
    ActivityType,
    AssistanceStatus,
    LearningInteraction,
)
from app.models.processed_deletion_event import ProcessedDeletionEvent
from app.models.skill_evidence import AlignmentType, SkillEvidence
from app.schemas.events import EventType
from app.services.learner_skill_state import lock_learner, rebuild_skill_state
from app.services.outbox import record_event


class InteractionConflictError(ValueError):
    """An assessment attempt already exists with different evidence."""


class InteractionDeletionError(ValueError):
    """The learner or learning context has been permanently deleted."""


@dataclass(frozen=True, slots=True)
class VerifiedInteraction:
    """Trusted, validated assessment outcome."""

    assessment_attempt_id: UUID
    learner_id: UUID
    context_id: UUID
    curriculum_association_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    item_id: UUID
    activity_type: ActivityType
    is_correct: bool
    assistance_status: AssistanceStatus
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class SkillAttribution:
    """Verified outcome attributed through an approved skill mapping."""

    skill_id: UUID
    skill_code: str
    mapping_id: UUID
    alignment_type: AlignmentType
    is_correct: bool


def lock_attempt(session: Session, attempt_id: UUID) -> None:
    """Prevent concurrent submissions of the same attempt."""
    digest = blake2b(b"attempt:" + attempt_id.bytes, digest_size=8).digest()
    key = int.from_bytes(digest, byteorder="big", signed=True)

    session.execute(
        text("SELECT pg_advisory_xact_lock(CAST(:key AS bigint))"),
        {"key": key},
    )


def record_verified_interaction(
    session: Session,
    submission: VerifiedInteraction,
    attributions: Iterable[SkillAttribution],
) -> LearningInteraction:
    """Record an interaction, its evidence and affected learner-skill states.

    The caller owns the transaction and must validate authorization,
    assessment provenance and curriculum mappings before calling this function.
    """
    if not session.in_transaction():
        raise RuntimeError("An active transaction is required")

    evidence_items = tuple(attributions)

    if submission.occurred_at.utcoffset() is None:
        raise ValueError("Interaction timestamp must be timezone-aware")

    if len({item.skill_id for item in evidence_items}) != len(evidence_items):
        raise ValueError("Duplicate canonical skill attribution")

    if len({item.skill_code for item in evidence_items}) != len(evidence_items):
        raise ValueError("Duplicate canonical skill code")

    lock_learner(session, submission.learner_id)
    deleted = session.scalar(
        select(ProcessedDeletionEvent.event_id)
        .where(
            ProcessedDeletionEvent.learner_id == submission.learner_id,
            or_(
                ProcessedDeletionEvent.context_id.is_(None),
                ProcessedDeletionEvent.context_id == submission.context_id,
            ),
        )
        .limit(1)
    )

    if deleted is not None:
        raise InteractionDeletionError("Learner or learning context has been deleted")
    lock_attempt(session, submission.assessment_attempt_id)

    payload = asdict(submission)

    existing = session.scalar(
        select(LearningInteraction).where(
            LearningInteraction.assessment_attempt_id == submission.assessment_attempt_id
        )
    )

    if existing is not None:
        stored_evidence = session.scalars(
            select(SkillEvidence).where(SkillEvidence.interaction_id == existing.interaction_id)
        ).all()

        stored_attributions = {
            SkillAttribution(
                skill_id=item.skill_id,
                skill_code=item.skill_code,
                mapping_id=item.mapping_id,
                alignment_type=item.alignment_type,
                is_correct=item.is_correct,
            )
            for item in stored_evidence
        }

        if any(
            getattr(existing, key) != value for key, value in payload.items()
        ) or stored_attributions != set(evidence_items):
            raise InteractionConflictError(
                "Assessment attempt already exists with different evidence"
            )

        return existing

    interaction = LearningInteraction(**payload)
    session.add(interaction)
    session.flush()

    for attribution in evidence_items:
        session.add(
            SkillEvidence(
                interaction_id=interaction.interaction_id,
                **asdict(attribution),
            )
        )

    session.flush()

    for attribution in evidence_items:
        state = rebuild_skill_state(
            session,
            submission.learner_id,
            attribution.skill_id,
            attribution.skill_code,
        )

        if state is None:
            raise RuntimeError("Skill state missing after evidence persistence")

        session.flush()

        record_event(
            session,
            EventType.LEARNER_SKILL_STATE_UPDATED,
            {
                "learner_id": state.learner_id,
                "state_id": state.state_id,
                "skill_id": state.skill_id,
                "skill_code": state.skill_code,
                "revision": state.revision,
            },
        )

    return interaction
