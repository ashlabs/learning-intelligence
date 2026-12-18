"""Authorized curriculum-specific learner progress."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_verified_learner_context
from app.core.config import CurriculumIntelligenceSettings
from app.core.security import bearer_scheme
from app.database.dependencies import get_database_session
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_associated_curriculum,
)
from app.integrations.identity_profile import VerifiedLearnerContext
from app.models.learner_skill_state import LearnerSkillState
from app.schemas.curriculum_progress import CurriculumProgressResponse
from app.schemas.learner_skill_state import LearnerSkillStateResponse
from app.services.curriculum_progress import project_curriculum_progress

router = APIRouter(
    prefix="/api/v1/learners/{learner_id}/curriculum-associations",
    tags=["Curriculum Progress"],
)


@router.get(
    "/{association_id}/progress",
    response_model=CurriculumProgressResponse,
)
def get_curriculum_progress(
    association_id: UUID,
    context: Annotated[
        VerifiedLearnerContext,
        Depends(get_verified_learner_context),
    ],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> CurriculumProgressResponse:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing access token",
        )

    try:
        associated = resolve_associated_curriculum(
            credentials.credentials,
            CurriculumIntelligenceSettings(),
            context.learner_id,
            context.context_id,
            association_id,
        )
    except CurriculumIntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from None

    statement = select(LearnerSkillState).where(LearnerSkillState.learner_id == context.learner_id)

    states = [
        LearnerSkillStateResponse.model_validate(state) for state in session.scalars(statement)
    ]

    try:
        return project_curriculum_progress(associated, states)
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Inconsistent learner skill state",
        ) from None
