"""Prepare learning pace features from consistent learner evidence."""

from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import LearningInteraction
from app.models.skill_evidence import SkillEvidence
from app.services.skill_progress import (
    EvidenceObservation,
    SkillProgressDetails,
    calculate_skill_progress_details,
)

MIN_ELIGIBLE_OPPORTUNITIES = 3


@dataclass(frozen=True, slots=True)
class LearningPaceFeatures:
    skill_code: str
    eligible_opportunities: int
    eligible_accuracy: float
    current_streak: int
    eligible_fraction: float


@dataclass(frozen=True, slots=True)
class LearningPaceSnapshot:
    skill_code: str
    state_id: UUID | None
    state_revision: int | None
    features: LearningPaceFeatures | None
    reason: str | None


def derive_prediction_features(
    skill_code: str,
    details: SkillProgressDetails,
) -> tuple[LearningPaceFeatures | None, str | None]:
    progress = details.progress

    if progress.total_evidence_count == 0:
        return None, "no_evidence"

    if progress.criterion_attained_at is not None:
        return None, "criterion_already_attained"

    eligible = progress.eligible_opportunity_count

    if eligible == 0:
        return None, "no_eligible_evidence"

    if eligible < MIN_ELIGIBLE_OPPORTUNITIES:
        return None, "insufficient_eligible_opportunities"

    if not details.latest_evidence_eligible:
        return None, "latest_evidence_ineligible"

    return LearningPaceFeatures(
        skill_code=skill_code,
        eligible_opportunities=eligible,
        eligible_accuracy=details.eligible_correct_count / eligible,
        current_streak=progress.current_correct_streak,
        eligible_fraction=eligible / progress.total_evidence_count,
    ), None


def load_prediction_snapshot(
    session: Session,
    learner_id: UUID,
    skill_code: str,
) -> LearningPaceSnapshot:
    """Retrieve state and supporting observations in one database read."""

    observations = (
        select(
            SkillEvidence.skill_id,
            SkillEvidence.skill_code,
            LearningInteraction.interaction_id,
            LearningInteraction.item_id,
            LearningInteraction.occurred_at,
            SkillEvidence.is_correct,
            LearningInteraction.assistance_status,
        )
        .select_from(SkillEvidence)
        .join(
            LearningInteraction,
            LearningInteraction.interaction_id == SkillEvidence.interaction_id,
        )
        .where(
            LearningInteraction.learner_id == learner_id,
            SkillEvidence.skill_code == skill_code,
        )
        .subquery()
    )

    statement = (
        select(
            LearnerSkillState,
            observations.c.interaction_id,
            observations.c.item_id,
            observations.c.occurred_at,
            observations.c.is_correct,
            observations.c.assistance_status,
        )
        .select_from(LearnerSkillState)
        .outerjoin(
            observations,
            and_(
                observations.c.skill_id == LearnerSkillState.skill_id,
                observations.c.skill_code == LearnerSkillState.skill_code,
            ),
        )
        .where(
            LearnerSkillState.learner_id == learner_id,
            LearnerSkillState.skill_code == skill_code,
        )
        .execution_options(populate_existing=True)
    )

    rows = session.execute(statement).all()

    if not rows:
        return LearningPaceSnapshot(
            skill_code=skill_code,
            state_id=None,
            state_revision=None,
            features=None,
            reason="no_evidence",
        )

    state = rows[0][0]

    details = calculate_skill_progress_details(
        EvidenceObservation(
            interaction_id=row.interaction_id,
            item_id=row.item_id,
            occurred_at=row.occurred_at,
            is_correct=row.is_correct,
            assistance_status=row.assistance_status,
        )
        for row in rows
        if row.interaction_id is not None
    )

    if any(getattr(state, key) != value for key, value in asdict(details.progress).items()):
        raise ValueError("Learner skill state and evidence are inconsistent")

    features, reason = derive_prediction_features(skill_code, details)

    return LearningPaceSnapshot(
        skill_code=skill_code,
        state_id=state.state_id,
        state_revision=state.revision,
        features=features,
        reason=reason,
    )
