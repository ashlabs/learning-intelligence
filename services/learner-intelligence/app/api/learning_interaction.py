"""Internal API for trusted assessment outcome submission."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import (
    get_authenticated_assessment_service,
    get_delegated_user_token,
)
from app.database.dependencies import get_database_session
from app.schemas.learning_interaction import (
    LearningInteractionRequest,
    LearningInteractionResponse,
)
from app.services.interaction_submission import (
    InteractionSubmissionError,
    prepare_verified_interaction,
)
from app.services.learning_interaction import (
    InteractionConflictError,
    InteractionDeletionError,
    record_verified_interaction,
)

router = APIRouter(
    prefix="/api/v1/internal",
    tags=["Internal Learning Interactions"],
)


@router.post(
    "/learning-interactions",
    response_model=LearningInteractionResponse,
    dependencies=[Depends(get_authenticated_assessment_service)],
)
def submit_learning_interaction(
    request: LearningInteractionRequest,
    user_token: Annotated[str, Depends(get_delegated_user_token)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearningInteractionResponse:
    try:
        submission, attributions = prepare_verified_interaction(
            request,
            user_token,
        )
    except InteractionSubmissionError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from None

    try:
        with session.begin():
            interaction = record_verified_interaction(
                session,
                submission,
                attributions,
            )

            response = LearningInteractionResponse(
                interaction_id=interaction.interaction_id,
                assessment_attempt_id=interaction.assessment_attempt_id,
                recorded_at=interaction.recorded_at,
                attributed_skill_count=len(attributions),
            )

    except InteractionConflictError:
        raise HTTPException(
            status_code=409,
            detail="Assessment attempt already exists with different evidence",
        ) from None

    except InteractionDeletionError:
        raise HTTPException(
            status_code=409,
            detail="Learner or learning context has been deleted",
        ) from None

    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Inconsistent learning evidence or skill state",
        ) from None

    return response
