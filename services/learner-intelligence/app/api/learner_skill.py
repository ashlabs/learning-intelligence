"""Authorized learner-skill progress retrieval."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_verified_learner
from app.core.config import PredictiveIntelligenceSettings
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import LearnerReference
from app.integrations.predictive_intelligence import (
    PredictiveIntelligenceUnavailableError,
    request_learning_pace_prediction,
)
from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import LearningInteraction
from app.models.skill_evidence import SkillEvidence
from app.schemas.learner_skill_state import LearnerSkillStateResponse
from app.schemas.learning_pace import LearnerPredictionResponse
from app.schemas.skill_evidence import (
    SkillEvidencePage,
    SkillEvidenceResponse,
)
from app.services.learning_pace import load_prediction_snapshot

router = APIRouter(
    prefix="/api/v1/learners/{learner_id}/skills",
    tags=["Learner Skills"],
)

logger = logging.getLogger(__name__)


@router.get("", response_model=list[LearnerSkillStateResponse])
def list_learner_skills(
    learner: Annotated[LearnerReference, Depends(get_verified_learner)],
    session: Annotated[Session, Depends(get_database_session)],
) -> list[LearnerSkillState]:
    statement = (
        select(LearnerSkillState)
        .where(LearnerSkillState.learner_id == learner.learner_id)
        .order_by(LearnerSkillState.skill_code)
    )

    return list(session.scalars(statement))


@router.get("/{skill_code}", response_model=LearnerSkillStateResponse)
def get_learner_skill(
    skill_code: str,
    learner: Annotated[LearnerReference, Depends(get_verified_learner)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearnerSkillState:
    statement = select(LearnerSkillState).where(
        LearnerSkillState.learner_id == learner.learner_id,
        LearnerSkillState.skill_code == skill_code,
    )

    state = session.scalars(statement).one_or_none()

    if state is None:
        raise HTTPException(
            status_code=404,
            detail="Learner skill state not found",
        )

    return state


@router.get("/{skill_code}/evidence", response_model=SkillEvidencePage)
def list_skill_evidence(
    skill_code: str,
    learner: Annotated[LearnerReference, Depends(get_verified_learner)],
    session: Annotated[Session, Depends(get_database_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SkillEvidencePage:
    statement = (
        select(SkillEvidence, LearningInteraction)
        .join(
            LearningInteraction,
            LearningInteraction.interaction_id == SkillEvidence.interaction_id,
        )
        .where(
            LearningInteraction.learner_id == learner.learner_id,
            SkillEvidence.skill_code == skill_code,
        )
        .order_by(
            LearningInteraction.occurred_at.desc(),
            LearningInteraction.interaction_id.desc(),
        )
        .offset(offset)
        .limit(limit + 1)
    )

    rows = session.execute(statement).all()

    items = [
        SkillEvidenceResponse(
            evidence_id=evidence.evidence_id,
            interaction_id=interaction.interaction_id,
            assessment_attempt_id=interaction.assessment_attempt_id,
            skill_id=evidence.skill_id,
            skill_code=evidence.skill_code,
            mapping_id=evidence.mapping_id,
            alignment_type=evidence.alignment_type,
            context_id=interaction.context_id,
            curriculum_association_id=interaction.curriculum_association_id,
            curriculum_id=interaction.curriculum_id,
            curriculum_revision=interaction.curriculum_revision,
            objective_id=interaction.objective_id,
            item_id=interaction.item_id,
            activity_type=interaction.activity_type,
            assistance_status=interaction.assistance_status,
            skill_is_correct=evidence.is_correct,
            interaction_is_correct=interaction.is_correct,
            occurred_at=interaction.occurred_at,
            recorded_at=interaction.recorded_at,
        )
        for evidence, interaction in rows[:limit]
    ]

    return SkillEvidencePage(
        items=items,
        limit=limit,
        offset=offset,
        has_more=len(rows) > limit,
    )


@router.get(
    "/{skill_code}/prediction",
    response_model=LearnerPredictionResponse,
)
def get_learning_pace_prediction(
    skill_code: str,
    learner: Annotated[LearnerReference, Depends(get_verified_learner)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearnerPredictionResponse:
    try:
        snapshot = load_prediction_snapshot(
            session,
            learner.learner_id,
            skill_code,
        )

    except ValueError:
        logger.exception("Learner prediction state inconsistent")

        return LearnerPredictionResponse(
            skill_code=skill_code,
            status="unavailable",
            reason="state_inconsistent",
        )

    finally:
        # Release the read transaction before remote inference.
        session.rollback()

    response_context = {
        "skill_code": snapshot.skill_code,
        "state_id": snapshot.state_id,
        "state_revision": snapshot.state_revision,
    }

    if snapshot.features is None:
        return LearnerPredictionResponse(
            **response_context,
            status="not_applicable",
            reason=snapshot.reason,
        )

    try:
        prediction = request_learning_pace_prediction(
            snapshot.features,
            PredictiveIntelligenceSettings(),
        )

    except PredictiveIntelligenceUnavailableError, ValidationError:
        logger.warning("Predictive Intelligence unavailable")

        return LearnerPredictionResponse(
            **response_context,
            status="unavailable",
            reason="inference_unavailable",
        )

    return LearnerPredictionResponse(
        **response_context,
        status=prediction.status,
        reason=prediction.reason,
        model_version=prediction.model_version,
        feature_schema_version=prediction.feature_schema_version,
        probabilities=prediction.probabilities,
        limitations=prediction.limitations,
    )
