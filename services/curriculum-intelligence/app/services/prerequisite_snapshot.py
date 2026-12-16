"""Prepare curriculum snapshots for prerequisite generation."""

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.extraction.fragment_normalization import normalize_fragments
from app.extraction.source_fragments import extract_source_fragments
from app.schemas.curriculum_structure import SourceReference
from app.schemas.prerequisite_generation import (
    PrerequisiteEvidenceInput,
    PrerequisiteGenerationInput,
    PrerequisiteObjectiveInput,
)
from app.services.curriculum_structure import (
    load_generation_sources,
    load_structure_entities,
)
from app.services.processing_job import ProcessingConflictError


@dataclass(frozen=True)
class PrerequisiteGenerationSnapshot:
    """Generation context and persistent identifier mappings."""

    generation_input: PrerequisiteGenerationInput
    objective_identifiers: dict[str, UUID]
    evidence_references: dict[str, dict]


def load_prerequisite_snapshot(
    session: Session,
    curriculum_id: UUID,
) -> PrerequisiteGenerationSnapshot:
    """Load curriculum objectives and supporting source evidence."""

    units, topics, objectives = load_structure_entities(session, curriculum_id)

    if not objectives:
        raise ProcessingConflictError("Curriculum has no learning objectives")

    segments, references = load_generation_sources(session, curriculum_id)

    fragments = normalize_fragments(extract_source_fragments(segments))

    segment_text = defaultdict(list)

    for fragment in fragments:
        segment_text[fragment.source_segment_id].append(fragment.text)

    evidence = []
    evidence_references = {}
    evidence_lookup = {}

    for segment_id, lines in segment_text.items():
        evidence_id = f"E{len(evidence) + 1:03d}"
        reference = references[segment_id]

        evidence.append(
            PrerequisiteEvidenceInput(
                evidence_id=evidence_id,
                text="\n".join(lines),
            )
        )

        evidence_references[evidence_id] = reference

        evidence_lookup[(UUID(reference["source_id"]), reference["segment_id"])] = evidence_id

    objective_inputs = []
    objective_identifiers = {}

    ordered_objectives = sorted(
        objectives.values(),
        key=lambda objective: (
            units[topics[objective.topic_id].unit_id].sequence_order,
            topics[objective.topic_id].sequence_order,
            objective.sequence_order,
            str(objective.objective_id),
        ),
    )

    for number, objective in enumerate(ordered_objectives, start=1):
        identifier = f"O{number:03d}"
        topic = topics[objective.topic_id]
        unit = units[topic.unit_id]

        source_evidence_ids = []

        for raw_reference in objective.source_references:
            reference = SourceReference.model_validate(raw_reference)

            evidence_id = evidence_lookup.get((reference.source_id, reference.segment_id))

            if evidence_id is None:
                raise ProcessingConflictError("Objective references unavailable source evidence")

            source_evidence_ids.append(evidence_id)

        objective_inputs.append(
            PrerequisiteObjectiveInput(
                objective_id=identifier,
                unit_title=unit.title,
                topic_title=topic.title,
                title=objective.title,
                description=objective.description,
                success_criteria=objective.success_criteria,
                source_evidence_ids=list(dict.fromkeys(source_evidence_ids)),
            )
        )

        objective_identifiers[identifier] = objective.objective_id

    return PrerequisiteGenerationSnapshot(
        generation_input=PrerequisiteGenerationInput(
            objectives=objective_inputs,
            source_evidence=evidence,
            target_objective_ids=list(objective_identifiers),
        ),
        objective_identifiers=objective_identifiers,
        evidence_references=evidence_references,
    )
