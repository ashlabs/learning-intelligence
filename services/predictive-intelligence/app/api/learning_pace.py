"""Authenticated learning pace inference endpoint."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import require_prediction_caller
from app.schemas.learning_pace import (
    LearningPaceRequest,
    LearningPaceResponse,
    PaceProbabilities,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/internal/learning-pace",
    tags=["Learning Pace"],
)

LIMITATIONS = [
    "historical_observed_outcomes_only",
    "not_validated_on_live_learners",
]


@router.post(
    "/predict",
    response_model=LearningPaceResponse,
    dependencies=[Depends(require_prediction_caller)],
)
def predict_learning_pace(
    payload: LearningPaceRequest,
    request: Request,
) -> LearningPaceResponse:
    runtime = getattr(request.app.state, "model_runtime", None)

    if runtime is None:
        raise HTTPException(
            status_code=503,
            detail="Model unavailable",
        )

    if payload.skill_code not in runtime.supported_skills:
        return LearningPaceResponse(
            status="not_applicable",
            reason="unsupported_skill",
            model_version=runtime.model_version,
            feature_schema_version=payload.feature_schema_version,
            limitations=LIMITATIONS,
        )

    features = payload.model_dump(exclude={"feature_schema_version", "horizons"})

    try:
        p3, p5 = runtime.predict(features)

    except Exception:
        logger.exception("Learning pace inference failed")

        raise HTTPException(
            status_code=503,
            detail="Inference unavailable",
        ) from None

    return LearningPaceResponse(
        status="available",
        model_version=runtime.model_version,
        feature_schema_version=payload.feature_schema_version,
        probabilities=PaceProbabilities(
            within_3=p3,
            within_5=p5,
        ),
        limitations=LIMITATIONS,
    )
