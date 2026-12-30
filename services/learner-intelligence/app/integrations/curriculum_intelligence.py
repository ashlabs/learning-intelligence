"""Authorized integration with Curriculum Intelligence."""

from urllib.parse import urlencode
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError

from app.core.config import CurriculumIntelligenceSettings
from app.integrations.identity_profile import SchoolProgressScope


class CurriculumIntegrationError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code


class AssociationReference(BaseModel):
    curriculum_association_id: UUID
    curriculum_id: UUID
    learning_context_id: UUID
    status: str


class CurriculumReference(BaseModel):
    curriculum_id: UUID
    draft_revision: int
    status: str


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
    skill_mappings: SkillMappingsReference


class AssociatedCurriculum(BaseModel):
    learner_id: UUID
    association: AssociationReference
    published: PublishedCurriculumReference


def resolve_associated_curriculum(
    access_token: str,
    settings: CurriculumIntelligenceSettings,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    *,
    school_scope: SchoolProgressScope | None = None,
) -> AssociatedCurriculum:
    url = (
        f"{settings.base_url.rstrip('/')}/api/v1"
        f"/learners/{learner_id}/contexts/{context_id}"
        f"/curriculum-associations/{association_id}/published"
    )

    if school_scope is not None:
        url += "?" + urlencode({
            "school_id": str(school_scope.school_id),
            "class_id": str(school_scope.class_id),
            "role": school_scope.role,
        })

    try:
        response = httpx2.get(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=settings.timeout,
        )
    except httpx2.RequestError as exc:
        raise CurriculumIntegrationError(503, "Curriculum Intelligence unavailable") from exc

    if response.status_code in {401, 403, 404, 409}:
        raise CurriculumIntegrationError(
            response.status_code,
            "Curriculum association unavailable or inaccessible",
        )

    if response.status_code != 200:
        raise CurriculumIntegrationError(503, "Curriculum Intelligence unavailable")

    try:
        result = AssociatedCurriculum.model_validate(response.json())
    except (ValidationError, ValueError) as exc:
        raise CurriculumIntegrationError(503, "Invalid published curriculum response") from exc

    association = result.association
    curriculum = result.published.curriculum
    mappings = result.published.skill_mappings

    if (
        result.learner_id != learner_id
        or association.learning_context_id != context_id
        or association.curriculum_association_id != association_id
        or association.curriculum_id != curriculum.curriculum_id
        or mappings.curriculum_id != curriculum.curriculum_id
        or mappings.draft_revision != curriculum.draft_revision
    ):
        raise CurriculumIntegrationError(503, "Inconsistent published curriculum response")

    return result
