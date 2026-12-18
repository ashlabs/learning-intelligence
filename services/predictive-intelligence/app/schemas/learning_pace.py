"""Learning pace prediction contract."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LearningPaceRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        allow_inf_nan=False,
    )

    feature_schema_version: Literal["1.0.0"]
    horizons: list[int]
    skill_code: str = Field(pattern=r"^MATH-[0-9]{3}$")
    eligible_opportunities: int = Field(ge=3)
    eligible_accuracy: float = Field(ge=0, le=1)
    current_streak: int = Field(ge=0, le=2)
    eligible_fraction: float = Field(gt=0, le=1)

    @field_validator("horizons")
    @classmethod
    def validate_horizons(cls, value: list[int]) -> list[int]:
        if value != [3, 5]:
            raise ValueError("Supported prediction horizons are [3, 5]")

        return value


class PaceProbabilities(BaseModel):
    within_3: float = Field(ge=0, le=1)
    within_5: float = Field(ge=0, le=1)


class LearningPaceResponse(BaseModel):
    status: Literal["available", "not_applicable"]
    reason: Literal["unsupported_skill"] | None = None
    model_version: str
    feature_schema_version: str
    probabilities: PaceProbabilities | None = None
    limitations: list[str]
