"""Retrieve authoritative curriculum excerpts for grounded generation."""

from collections import defaultdict
from hashlib import sha256
from uuid import UUID

import httpx2
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
)
from app.schemas.assessment_item import SourceSegmentReference
from app.services.item_admission import ResolvedAssessmentScope

MAX_SOURCE_SEGMENTS = 32
MAX_GROUNDING_CHARACTERS = 16000


class ExtractedSegment(BaseModel):
    segment_id: str
    text: str


class ExtractedSource(BaseModel):
    source_id: UUID
    curriculum_id: UUID
    extraction_segments: list[ExtractedSegment]


class GroundingExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reference: SourceSegmentReference
    text: str
    content_hash: str


def retrieve_extracted_source(
    access_token: str,
    settings: CurriculumIntelligenceSettings,
    curriculum_id: UUID,
    source_id: UUID,
) -> ExtractedSource:
    """Retrieve authorized extracted source content."""

    url = (
        f"{settings.base_url.rstrip('/')}"
        f"/api/v1/curricula/{curriculum_id}"
        f"/sources/{source_id}/extracted-text"
    )

    try:
        response = httpx2.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise CurriculumIntegrationError(
            503,
            "Curriculum source unavailable",
        ) from None

    if response.status_code in {401, 403, 404, 409}:
        raise CurriculumIntegrationError(
            response.status_code,
            "Curriculum source unavailable or inaccessible",
        )

    if response.status_code != 200:
        raise CurriculumIntegrationError(
            503,
            "Curriculum source unavailable",
        )

    try:
        source = ExtractedSource.model_validate(response.json())
    except ValidationError, ValueError:
        raise CurriculumIntegrationError(
            503,
            "Invalid extracted source response",
        ) from None

    if source.source_id != source_id or source.curriculum_id != curriculum_id:
        raise CurriculumIntegrationError(
            503,
            "Inconsistent curriculum source identity",
        )

    return source


def retrieve_grounding_excerpts(
    access_token: str,
    settings: CurriculumIntelligenceSettings,
    scope: ResolvedAssessmentScope,
) -> tuple[GroundingExcerpt, ...]:
    """Retrieve only source segments referenced by the approved objective."""

    if scope.curriculum_status != "approved":
        raise CurriculumIntegrationError(
            409,
            "Approved curriculum required",
        )

    if len(scope.source_references) > MAX_SOURCE_SEGMENTS:
        raise CurriculumIntegrationError(
            422,
            "Grounding source segment limit exceeded",
        )

    grouped = defaultdict(list)

    for reference in sorted(
        scope.source_references,
        key=lambda ref: (str(ref.source_id), ref.segment_id),
    ):
        grouped[reference.source_id].append(reference)

    excerpts = []
    total_characters = 0

    for source_id, references in grouped.items():
        source = retrieve_extracted_source(
            access_token,
            settings,
            scope.curriculum_id,
            source_id,
        )

        segments = {segment.segment_id: segment for segment in source.extraction_segments}

        if len(segments) != len(source.extraction_segments):
            raise CurriculumIntegrationError(
                503,
                "Duplicate extracted source segments",
            )

        for reference in references:
            segment = segments.get(reference.segment_id)

            if segment is None or not segment.text.strip():
                raise CurriculumIntegrationError(
                    503,
                    "Referenced curriculum source segment unavailable",
                )

            total_characters += len(segment.text)

            if total_characters > MAX_GROUNDING_CHARACTERS:
                raise CurriculumIntegrationError(
                    422,
                    "Grounding context exceeds permitted size",
                )

            excerpts.append(
                GroundingExcerpt(
                    reference=reference,
                    text=segment.text,
                    content_hash=sha256(segment.text.encode("utf-8")).hexdigest(),
                )
            )

    return tuple(excerpts)
