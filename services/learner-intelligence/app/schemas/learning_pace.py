"""Learning pace integration and learner-facing response schemas."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PaceProbabilities(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        strict=True,
    )

    within_3: float = Field(ge=0, le=1)
    within_5: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_horizons(self):
        if self.within_5 < self.within_3:
            raise ValueError("Inconsistent horizon probabilities")

        return self


class PredictiveInferenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["available", "not_applicable"]
    reason: Literal["unsupported_skill"] | None
    model_version: str = Field(min_length=1)
    feature_schema_version: Literal["1.0.0"]
    probabilities: PaceProbabilities | None
    limitations: list[str]

    @model_validator(mode="after")
    def validate_applicability(self):
        if self.status == "available":
            if self.probabilities is None or self.reason is not None:
                raise ValueError("Invalid available prediction")

        elif self.probabilities is not None or self.reason != "unsupported_skill":
            raise ValueError("Invalid inapplicable prediction")

        return self


class LearnerPredictionResponse(BaseModel):
    skill_code: str
    state_id: UUID | None = None
    state_revision: int | None = None

    status: Literal["available", "not_applicable", "unavailable"]
    reason: str | None = None

    model_version: str | None = None
    feature_schema_version: Literal["1.0.0"] = "1.0.0"

    probabilities: PaceProbabilities | None = None
    limitations: list[str] = Field(default_factory=list)
