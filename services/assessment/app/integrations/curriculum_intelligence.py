"""Authorized curriculum retrieval and assessment scope resolution."""

from dataclasses import dataclass
from uuid import UUID

import httpx2
from pydantic import BaseModel, Field, ValidationError

from app.core.config import CurriculumIntelligenceSettings
from app.schemas.assessment_item import SourceSegmentReference
from app.services.item_admission import ResolvedAssessmentScope


class CurriculumIntegrationError(Exception):
    """Curriculum authorization or integration failure."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code


class CurriculumReference(BaseModel):
    curriculum_id: UUID
    draft_revision: int = Field(ge=0)
    status: str
    subject: str
    created_by_account_id: UUID


class PublishedSourceReference(BaseModel):
    source_id: UUID
    segment_id: str = Field(min_length=1, max_length=256)


class ObjectiveReference(BaseModel):
    objective_id: UUID
    title: str
    description: str
    success_criteria: list[str]
    source_references: list[PublishedSourceReference]


class TopicReference(BaseModel):
    objectives: list[ObjectiveReference]


class UnitReference(BaseModel):
    topics: list[TopicReference]


class StructureReference(BaseModel):
    curriculum_id: UUID
    draft_revision: int
    units: list[UnitReference]


class SkillMappingReference(BaseModel):
    mapping_id: UUID
    skill_id: UUID
    skill_code: str
    skill_status: str
    alignment_type: str
    review_status: str


class ObjectiveMappingReference(BaseModel):
    objective_id: UUID
    resolution_status: str
    mappings: list[SkillMappingReference]


class SkillMappingsReference(BaseModel):
    curriculum_id: UUID
    draft_revision: int
    objectives: list[ObjectiveMappingReference]


class PublishedCurriculumReference(BaseModel):
    curriculum: CurriculumReference
    structure: StructureReference
    skill_mappings: SkillMappingsReference


@dataclass(frozen=True, slots=True)
class ResolvedAuthoringContext:
    """Verified assessment scope and authoritative objective content."""

    scope: ResolvedAssessmentScope
    objective: ObjectiveReference


def retrieve_published_curriculum(
    access_token: str,
    settings: CurriculumIntelligenceSettings,
    curriculum_id: UUID,
) -> PublishedCurriculumReference:
    """Retrieve an authorized published curriculum."""

    url = f"{settings.base_url.rstrip('/')}/api/v1/curricula/{curriculum_id}/published"

    try:
        response = httpx2.get(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise CurriculumIntegrationError(
            503,
            "Curriculum Intelligence unavailable",
        ) from None

    if response.status_code in {401, 403, 404, 409}:
        raise CurriculumIntegrationError(
            response.status_code,
            "Curriculum unavailable or inaccessible",
        )

    if response.status_code != 200:
        raise CurriculumIntegrationError(
            503,
            "Curriculum Intelligence unavailable",
        )

    try:
        return PublishedCurriculumReference.model_validate(response.json())
    except ValueError, ValidationError:
        raise CurriculumIntegrationError(
            503,
            "Invalid published curriculum response",
        ) from None


def resolve_authoring_context(
    access_token: str,
    settings: CurriculumIntelligenceSettings,
    *,
    account_id: UUID,
    curriculum_id: UUID,
    curriculum_revision: int,
    objective_id: UUID,
    skill_id: UUID | None,
) -> ResolvedAuthoringContext:
    """Establish the trusted scope for authoring an assessment item."""

    published = retrieve_published_curriculum(
        access_token,
        settings,
        curriculum_id,
    )

    return resolve_published_context(
        published,
        account_id=account_id,
        curriculum_id=curriculum_id,
        curriculum_revision=curriculum_revision,
        objective_id=objective_id,
        skill_id=skill_id,
    )


def resolve_published_context(
    published: PublishedCurriculumReference,
    *,
    curriculum_id: UUID,
    curriculum_revision: int,
    objective_id: UUID,
    skill_id: UUID | None,
    account_id: UUID | None = None,
) -> ResolvedAuthoringContext:
    """Validate assessment scope against authoritative published content."""

    curriculum = published.curriculum
    structure = published.structure
    mappings = published.skill_mappings

    if (
        curriculum.curriculum_id != curriculum_id
        or structure.curriculum_id != curriculum_id
        or mappings.curriculum_id != curriculum_id
        or structure.draft_revision != curriculum.draft_revision
        or mappings.draft_revision != curriculum.draft_revision
    ):
        raise CurriculumIntegrationError(
            503,
            "Inconsistent published curriculum response",
        )

    if account_id is not None and curriculum.created_by_account_id != account_id:
        raise CurriculumIntegrationError(
            403,
            "Curriculum ownership required",
        )

    if curriculum.status != "approved":
        raise CurriculumIntegrationError(
            409,
            "An active approved curriculum is required",
        )

    if curriculum.draft_revision != curriculum_revision:
        raise CurriculumIntegrationError(
            409,
            "Curriculum revision mismatch",
        )

    if curriculum.subject.strip().casefold() != "mathematics":
        raise CurriculumIntegrationError(
            422,
            "Subject not supported for assessment",
        )

    objectives = [
        objective
        for unit in structure.units
        for topic in unit.topics
        for objective in topic.objectives
    ]

    objective_index = {objective.objective_id: objective for objective in objectives}
    mapping_index = {mapping.objective_id: mapping for mapping in mappings.objectives}

    if (
        len(objective_index) != len(objectives)
        or len(mapping_index) != len(mappings.objectives)
        or objective_index.keys() != mapping_index.keys()
    ):
        raise CurriculumIntegrationError(
            503,
            "Inconsistent curriculum objective mappings",
        )

    objective = objective_index.get(objective_id)

    if objective is None:
        raise CurriculumIntegrationError(
            404,
            "Learning objective not found",
        )

    resolution = mapping_index[objective_id]

    alignment_type = None
    classification_skill_code = None

    if resolution.resolution_status == "mapped":
        eligible = [
            mapping
            for mapping in resolution.mappings
            if mapping.skill_id == skill_id
            and mapping.review_status == "approved"
            and mapping.skill_status == "active"
            and mapping.alignment_type in {"direct", "partial"}
        ]

        if len(eligible) != 1:
            raise CurriculumIntegrationError(
                422,
                "An approved active skill mapping is required",
            )

        alignment_type = eligible[0].alignment_type
        classification_skill_code = eligible[0].skill_code

    elif resolution.resolution_status == "unsupported":
        if skill_id is not None:
            raise CurriculumIntegrationError(
                422,
                "Objective has no supported canonical skill mapping",
            )

    else:
        raise CurriculumIntegrationError(
            409,
            "Objective mapping resolution is incomplete",
        )

    scope = ResolvedAssessmentScope(
        curriculum_id=curriculum_id,
        curriculum_revision=curriculum_revision,
        objective_id=objective_id,
        curriculum_status=curriculum.status,
        subject=curriculum.subject,
        skill_id=skill_id,
        alignment_type=alignment_type,
        classification_skill_code=classification_skill_code,
        source_references=frozenset(
            SourceSegmentReference(
                source_id=reference.source_id,
                segment_id=reference.segment_id,
            )
            for reference in objective.source_references
        ),
    )

    return ResolvedAuthoringContext(
        scope=scope,
        objective=objective,
    )
