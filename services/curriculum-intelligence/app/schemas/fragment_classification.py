"""Structured output contract for batch fragment classification."""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.curriculum_inventory import FragmentDisposition


class FragmentClassificationResult(BaseModel):
    """Classification results for one primary fragment batch."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    batch_id: str = Field(min_length=1)

    fragment_dispositions: list[FragmentDisposition] = Field(
        min_length=1,
    )
