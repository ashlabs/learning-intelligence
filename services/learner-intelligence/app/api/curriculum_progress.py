"""Authorized curriculum-specific learner progress."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account, get_verified_learner_context
from app.core.config import CurriculumIntelligenceSettings, IdentityProfileSettings
from app.core.security import bearer_scheme
from app.database.dependencies import get_database_session
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_associated_curriculum,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    ActiveAccount,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    SchoolProgressScope,
    VerifiedLearnerContext,
    resolve_school_learner_context,
)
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

    return _load_progress(association_id, context, credentials.credentials, session)


@router.get(
    "/{association_id}/school-progress",
    response_model=CurriculumProgressResponse,
)
def get_school_curriculum_progress(
    learner_id: UUID,
    association_id: UUID,
    context_id: UUID,
    school_id: UUID,
    class_id: UUID,
    role: Literal["teacher", "administrator"],
    account: Annotated[ActiveAccount, Depends(get_active_account)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[Session, Depends(get_database_session)],
) -> CurriculumProgressResponse:
    """Read assigned curriculum progress without granting staff personal access."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Invalid or missing access token")

    scope = SchoolProgressScope(school_id, class_id, role)
    try:
        context = resolve_school_learner_context(
            credentials.credentials, IdentityProfileSettings(), learner_id, context_id, scope,
        )
    except AccountAuthenticationError:
        raise HTTPException(status_code=401, detail="Invalid access token") from None
    except LearnerContextNotFoundError:
        raise HTTPException(status_code=404, detail="Class learner context not found") from None
    except LearnerContextAccessDeniedError:
        raise HTTPException(status_code=403, detail="Class learner context access denied") from None
    except IdentityProfileUnavailableError:
        raise HTTPException(status_code=503, detail="Class authorization unavailable") from None

    return _load_progress(association_id, context, credentials.credentials, session, scope)


def _load_progress(
    association_id: UUID,
    context: VerifiedLearnerContext,
    access_token: str,
    session: Session,
    school_scope: SchoolProgressScope | None = None,
) -> CurriculumProgressResponse:
    try:
        # Preserve the original personal API call contract when school scope is absent.
        args = (
            access_token,
            CurriculumIntelligenceSettings(),
            context.learner_id,
            context.context_id,
            association_id,
        )
        associated = (
            resolve_associated_curriculum(*args, school_scope=school_scope)
            if school_scope is not None else resolve_associated_curriculum(*args)
        )
    except CurriculumIntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from None

    if school_scope is not None and (
        associated.association.status != "active"
        or associated.published.curriculum.status != "approved"
    ):
        raise HTTPException(status_code=404, detail="Active published assignment not found")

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
