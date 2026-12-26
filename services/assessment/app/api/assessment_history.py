"""Authorized learner practice-history endpoint."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.assessment_presentation import (
    AccessToken,
    AuthorizedAccount,
    DatabaseSession,
    presentation_errors,
)
from app.integrations.assessment_context import resolve_associated_curriculum
from app.schemas.assessment_history import PracticeHistoryPage
from app.services.assessment_history import load_practice_history

router = APIRouter(
    prefix=(
        "/api/v1/learners/{learner_id}/contexts/{context_id}"
        "/curriculum-associations/{association_id}"
        "/assessment-presentations"
    ),
    tags=["Assessment Presentations"],
)


@router.get("", response_model=PracticeHistoryPage)
def practice_history(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    with presentation_errors():
        curriculum = resolve_associated_curriculum(
            access_token,
            learner_id,
            context_id,
            association_id,
            student_account_id=account.account_id,
        )

        return load_practice_history(
            session,
            learner_id=learner_id,
            context_id=context_id,
            association_id=association_id,
            account_id=account.account_id,
            curriculum_id=curriculum.association.curriculum_id,
            offset=offset,
            limit=limit,
        )
