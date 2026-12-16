"""Persistence and reconstruction of learner-skill state."""

from dataclasses import asdict
from hashlib import blake2b
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import LearningInteraction
from app.models.skill_evidence import SkillEvidence
from app.services.skill_progress import (
    EvidenceObservation,
    calculate_skill_progress,
)


def lock_learner(session: Session, learner_id: UUID) -> None:
    """Serialize writes for a learner within the current transaction."""
    digest = blake2b(b"learner:" + learner_id.bytes, digest_size=8).digest()
    key = int.from_bytes(digest, byteorder="big", signed=True)

    session.execute(
        text("SELECT pg_advisory_xact_lock(CAST(:key AS bigint))"),
        {"key": key},
    )


def rebuild_skill_state(
    session: Session,
    learner_id: UUID,
    skill_id: UUID,
    skill_code: str,
) -> LearnerSkillState | None:
    """Reconstruct state from persisted skill evidence.

    The caller must hold the learner lock and own the transaction.
    """
    session.flush()

    state = session.scalar(
        select(LearnerSkillState).where(
            LearnerSkillState.learner_id == learner_id,
            LearnerSkillState.skill_code == skill_code,
        )
    )

    if state is not None and state.skill_id != skill_id:
        raise ValueError("Canonical skill identity mismatch")

    rows = session.execute(
        select(SkillEvidence, LearningInteraction)
        .join(
            LearningInteraction,
            SkillEvidence.interaction_id == LearningInteraction.interaction_id,
        )
        .where(
            LearningInteraction.learner_id == learner_id,
            SkillEvidence.skill_id == skill_id,
            SkillEvidence.skill_code == skill_code,
        )
    ).all()

    if not rows:
        if state is not None:
            session.delete(state)
            session.flush()
        return None

    progress = calculate_skill_progress(
        EvidenceObservation(
            interaction_id=interaction.interaction_id,
            item_id=interaction.item_id,
            occurred_at=interaction.occurred_at,
            is_correct=evidence.is_correct,
            assistance_status=interaction.assistance_status,
        )
        for evidence, interaction in rows
    )

    values = asdict(progress)

    if state is None:
        state = LearnerSkillState(
            learner_id=learner_id,
            skill_id=skill_id,
            skill_code=skill_code,
            revision=1,
            **values,
        )
        session.add(state)
    elif any(getattr(state, key) != value for key, value in values.items()):
        for key, value in values.items():
            setattr(state, key, value)

        state.revision += 1

    session.flush()
    return state
