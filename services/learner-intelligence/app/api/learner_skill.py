"""Authorized learner-skill progress retrieval."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_verified_learner
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import LearnerReference
from app.models.learner_skill_state import LearnerSkillState
from app.models.learning_interaction import LearningInteraction
from app.models.skill_evidence import SkillEvidence
from app.schemas.learner_skill_state import LearnerSkillStateResponse
from app.schemas.skill_evidence import (
    SkillEvidencePage,
    SkillEvidenceResponse,
)

router = APIRouter(
    prefix="/api/v1/learners/{learner_id}/skills",
    tags=["Learner Skills"],
)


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
