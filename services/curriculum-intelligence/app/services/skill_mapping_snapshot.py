"""Prepare snapshots for canonical skill mapping generation."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.canonical_skill import CanonicalSkillStatus
from app.models.learning_objective import MappingResolutionStatus
from app.schemas.skill_mapping_generation import (
    CanonicalSkillInput,
    SkillMappingGenerationInput,
    SkillMappingObjectiveInput,
)
from app.services.canonical_skill import list_canonical_skills
from app.services.curriculum_structure import load_structure_entities
from app.services.processing_job import ProcessingConflictError


@dataclass(frozen=True)
class SkillMappingGenerationSnapshot:
    """Generation input and persistent identifier mappings."""

    generation_input: SkillMappingGenerationInput
    objective_identifiers: dict[str, UUID]
    skill_identifiers: dict[str, UUID]


def load_skill_mapping_snapshot(
    session: Session,
    curriculum_id: UUID,
) -> SkillMappingGenerationSnapshot:
    """Snapshot pending objectives and active canonical skills."""

    units, topics, objectives = load_structure_entities(session, curriculum_id)

    ordered_objectives = sorted(
        objectives.values(),
        key=lambda objective: (
            units[topics[objective.topic_id].unit_id].sequence_order,
            topics[objective.topic_id].sequence_order,
            objective.sequence_order,
            str(objective.objective_id),
        ),
    )

    objective_inputs = []
    objective_identifiers = {}

    for number, objective in enumerate(ordered_objectives, start=1):
        if objective.mapping_resolution_status != MappingResolutionStatus.PENDING:
            continue

        identifier = f"O{number:03d}"

        topic = topics[objective.topic_id]
        unit = units[topic.unit_id]

        objective_inputs.append(
            SkillMappingObjectiveInput(
                objective_id=identifier,
                unit_title=unit.title,
                topic_title=topic.title,
                title=objective.title,
                description=objective.description,
                success_criteria=objective.success_criteria,
            )
        )

        objective_identifiers[identifier] = objective.objective_id

    if not objective_inputs:
        raise ProcessingConflictError("Curriculum has no pending learning objectives")

    skills = list_canonical_skills(
        session,
        skill_status=CanonicalSkillStatus.ACTIVE,
    )

    if not skills:
        raise ProcessingConflictError("No active canonical skills available")

    return SkillMappingGenerationSnapshot(
        generation_input=SkillMappingGenerationInput(
            objectives=objective_inputs,
            canonical_skills=[
                CanonicalSkillInput(
                    skill_code=skill.skill_code,
                    name=skill.name,
                    description=skill.description,
                    subject=skill.subject,
                )
                for skill in skills
            ],
        ),
        objective_identifiers=objective_identifiers,
        skill_identifiers={skill.skill_code: skill.skill_id for skill in skills},
    )
