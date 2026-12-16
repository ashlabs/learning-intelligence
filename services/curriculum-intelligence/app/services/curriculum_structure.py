"""Persist validated curriculum drafts with source provenance."""

from copy import deepcopy
from uuid import UUID, uuid4

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.generation.curriculum import CurriculumGenerationResult
from app.models.curriculum import Curriculum
from app.models.curriculum_source import CurriculumSource, ExtractionStatus
from app.models.learning_objective import LearningObjective
from app.models.prerequisite import Prerequisite
from app.models.skill_mapping import SkillMapping
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas.curriculum_structure import (
    CurriculumStructureResponse,
    CurriculumStructureUpdate,
    LearningObjectiveContent,
    TopicContent,
    UnitContent,
)
from app.services.curriculum import (
    get_curriculum,
    validate_draft,
    validate_revision,
)
from app.services.processing_job import ProcessingConflictError


class StructureValidationError(ValueError):
    """Invalid curriculum structure or source evidence."""


def load_generation_sources(session: Session, curriculum_id: UUID):
    """Snapshot extracted segments and namespace their identifiers by source."""
    sources = session.scalars(
        select(CurriculumSource)
        .where(CurriculumSource.curriculum_id == curriculum_id)
        .order_by(CurriculumSource.created_at, CurriculumSource.source_id)
    ).all()
    if not sources or any(
        source.extraction_status != ExtractionStatus.EXTRACTED or not source.extraction_segments
        for source in sources
    ):
        raise ProcessingConflictError("All curriculum sources must be extracted")

    segments = []
    references = {}
    for source in sources:
        for original in source.extraction_segments:
            segment = deepcopy(original)
            original_id = segment["segment_id"]
            identifier = f"{source.source_id}:{original_id}"
            if identifier in references:
                raise ProcessingConflictError("Duplicate source segment identifier")
            segment["segment_id"] = identifier
            references[identifier] = {
                "source_id": str(source.source_id),
                "segment_id": original_id,
                **{
                    key: original[key]
                    for key in (
                        "reference_type",
                        "page_number",
                        "start_line",
                        "end_line",
                        "heading_path",
                    )
                    if key in original
                },
            }
            segments.append(segment)
    return segments, references


def build_source_references(content, references: dict) -> list[dict]:
    """Resolve generated identifiers to original document locations."""
    return [
        {**deepcopy(references[identifier]), "derivation": content.derivation}
        for identifier in content.source_segment_ids
    ]


def replace_structure(
    session: Session,
    curriculum: Curriculum,
    result: CurriculumGenerationResult,
    references: dict,
    overwrite_existing: bool,
) -> dict:
    """Replace an unapproved structure within the caller's transaction.

    The caller must lock the curriculum and validate its revision and status.
    Existing mappings and prerequisites are protected rather than deleted.
    """
    unit_ids = list(
        session.scalars(select(Unit.unit_id).where(Unit.curriculum_id == curriculum.curriculum_id))
    )
    if unit_ids:
        if not overwrite_existing:
            raise ProcessingConflictError("Existing structure requires overwrite confirmation")
        topic_ids = list(session.scalars(select(Topic.topic_id).where(Topic.unit_id.in_(unit_ids))))
        objective_ids = list(
            session.scalars(
                select(LearningObjective.objective_id).where(
                    LearningObjective.topic_id.in_(topic_ids)
                )
            )
        )
        if objective_ids:
            mapping = session.scalar(
                select(SkillMapping.mapping_id)
                .where(SkillMapping.objective_id.in_(objective_ids))
                .limit(1)
            )
            dependency = session.scalar(
                select(Prerequisite.prerequisite_id)
                .where(
                    or_(
                        Prerequisite.objective_id.in_(objective_ids),
                        Prerequisite.prerequisite_objective_id.in_(objective_ids),
                    )
                )
                .limit(1)
            )
            if mapping is not None or dependency is not None:
                raise ProcessingConflictError(
                    "Existing mappings or prerequisites prevent replacement"
                )
            session.execute(
                delete(LearningObjective).where(LearningObjective.objective_id.in_(objective_ids))
            )
        if topic_ids:
            session.execute(delete(Topic).where(Topic.topic_id.in_(topic_ids)))
        session.execute(delete(Unit).where(Unit.unit_id.in_(unit_ids)))

    evidence_index = {"units": {}, "topics": {}, "objectives": {}}
    counts = {"unit_count": 0, "topic_count": 0, "objective_count": 0}
    for unit_number, generated_unit in enumerate(result.curriculum.units, start=1):
        unit_id = uuid4()
        inventory_unit = result.inventory[unit_number - 1]
        session.add(
            Unit(
                unit_id=unit_id,
                curriculum_id=curriculum.curriculum_id,
                title=generated_unit.title,
                description=generated_unit.description,
                sequence_order=unit_number,
                source_references=build_source_references(generated_unit, references),
            )
        )
        evidence_index["units"][str(unit_id)] = inventory_unit["unit_id"]
        counts["unit_count"] += 1
        session.flush()
        expansion = result.expansions[unit_number - 1]
        expanded_topics = {topic.topic_id: topic for topic in expansion.topics}
        for topic_number, generated_topic in enumerate(generated_unit.topics, start=1):
            topic_id = uuid4()
            inventory_topic = inventory_unit["topics"][topic_number - 1]
            session.add(
                Topic(
                    topic_id=topic_id,
                    unit_id=unit_id,
                    title=generated_topic.title,
                    description=generated_topic.description,
                    sequence_order=topic_number,
                    source_references=build_source_references(generated_topic, references),
                )
            )
            evidence_index["topics"][str(topic_id)] = inventory_topic["topic_id"]
            counts["topic_count"] += 1
            session.flush()
            expanded_topic = expanded_topics[inventory_topic["topic_id"]]
            for objective_number, generated_objective in enumerate(
                generated_topic.objectives, start=1
            ):
                objective_id = uuid4()
                expanded_objective = expanded_topic.objectives[objective_number - 1]
                session.add(
                    LearningObjective(
                        objective_id=objective_id,
                        topic_id=topic_id,
                        title=generated_objective.title,
                        description=generated_objective.description,
                        sequence_order=objective_number,
                        success_criteria=list(generated_objective.success_criteria),
                        source_references=build_source_references(generated_objective, references),
                    )
                )
                evidence_index["objectives"][str(objective_id)] = {
                    "topic_id": inventory_topic["topic_id"],
                    "objective_number": objective_number,
                    "source_concept_ids": list(expanded_objective.source_concept_ids),
                }
                counts["objective_count"] += 1
    session.flush()
    return {**counts, "evidence_index": evidence_index}


def get_curriculum_structure(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> CurriculumStructureResponse:
    """Retrieve the ordered curriculum hierarchy."""

    curriculum = get_curriculum(
        session,
        account_id,
        curriculum_id,
    )

    units = session.scalars(
        select(Unit).where(Unit.curriculum_id == curriculum_id).order_by(Unit.sequence_order)
    ).all()

    topics = session.scalars(
        select(Topic)
        .join(Unit, Topic.unit_id == Unit.unit_id)
        .where(Unit.curriculum_id == curriculum_id)
        .order_by(Topic.sequence_order)
    ).all()

    objectives = session.scalars(
        select(LearningObjective)
        .join(Topic, LearningObjective.topic_id == Topic.topic_id)
        .join(Unit, Topic.unit_id == Unit.unit_id)
        .where(Unit.curriculum_id == curriculum_id)
        .order_by(LearningObjective.sequence_order)
    ).all()

    objectives_by_topic = {}

    for objective in objectives:
        objectives_by_topic.setdefault(objective.topic_id, []).append(
            LearningObjectiveContent(
                objective_id=objective.objective_id,
                title=objective.title,
                description=objective.description,
                source_references=objective.source_references,
                success_criteria=objective.success_criteria,
            )
        )

    topics_by_unit = {}

    for topic in topics:
        topics_by_unit.setdefault(topic.unit_id, []).append(
            TopicContent(
                topic_id=topic.topic_id,
                title=topic.title,
                description=topic.description,
                source_references=topic.source_references,
                objectives=objectives_by_topic.get(topic.topic_id, []),
            )
        )

    return CurriculumStructureResponse(
        curriculum_id=curriculum.curriculum_id,
        draft_revision=curriculum.draft_revision,
        units=[
            UnitContent(
                unit_id=unit.unit_id,
                title=unit.title,
                description=unit.description,
                source_references=unit.source_references,
                topics=topics_by_unit.get(unit.unit_id, []),
            )
            for unit in units
        ],
    )


def validate_structure_references(
    session: Session,
    curriculum_id: UUID,
    request: CurriculumStructureUpdate,
) -> None:
    """Validate source ownership and segment references."""

    sources = session.scalars(
        select(CurriculumSource).where(
            CurriculumSource.curriculum_id == curriculum_id,
            CurriculumSource.extraction_status == ExtractionStatus.EXTRACTED,
        )
    ).all()

    valid_references = {
        (source.source_id, segment["segment_id"]): segment
        for source in sources
        for segment in source.extraction_segments
    }

    def validate_element(element):
        seen = set()

        for reference in element.source_references:
            key = (reference.source_id, reference.segment_id)

            if key not in valid_references:
                raise StructureValidationError("Invalid curriculum source reference")

            if key in seen:
                raise StructureValidationError("Duplicate curriculum source reference")

            seen.add(key)
            segment = valid_references[key]

            for field in (
                "reference_type",
                "page_number",
                "start_line",
                "end_line",
                "heading_path",
            ):
                supplied = getattr(reference, field)

                if supplied is not None and supplied != segment.get(field):
                    raise StructureValidationError(f"Inconsistent source reference: {field}")

    for unit in request.units:
        validate_element(unit)

        for topic in unit.topics:
            validate_element(topic)

            for objective in topic.objectives:
                validate_element(objective)


def validate_structure_identifiers(
    request: CurriculumStructureUpdate,
) -> None:
    """Reject repeated identifiers within the submitted hierarchy."""

    seen = set()

    def validate_identifier(identifier):
        if identifier is None:
            return

        if identifier in seen:
            raise StructureValidationError(f"Duplicate element identifier: {identifier}")

        seen.add(identifier)

    for unit in request.units:
        validate_identifier(unit.unit_id)

        for topic in unit.topics:
            validate_identifier(topic.topic_id)

            for objective in topic.objectives:
                validate_identifier(objective.objective_id)


def load_structure_entities(
    session: Session,
    curriculum_id: UUID,
):
    """Load existing curriculum entities indexed by identifier."""

    units = session.scalars(select(Unit).where(Unit.curriculum_id == curriculum_id)).all()

    topics = session.scalars(
        select(Topic).where(Topic.unit_id.in_([unit.unit_id for unit in units]))
    ).all()

    objectives = session.scalars(
        select(LearningObjective).where(
            LearningObjective.topic_id.in_([topic.topic_id for topic in topics])
        )
    ).all()

    return (
        {unit.unit_id: unit for unit in units},
        {topic.topic_id: topic for topic in topics},
        {objective.objective_id: objective for objective in objectives},
    )


def validate_existing_elements(
    request: CurriculumStructureUpdate,
    units: dict,
    topics: dict,
    objectives: dict,
) -> None:
    """Ensure submitted identifiers belong to the curriculum."""

    for unit in request.units:
        if unit.unit_id is not None and unit.unit_id not in units:
            raise StructureValidationError("Unknown unit identifier")

        for topic in unit.topics:
            if topic.topic_id is not None and topic.topic_id not in topics:
                raise StructureValidationError("Unknown topic identifier")

            for objective in topic.objectives:
                if objective.objective_id is not None and objective.objective_id not in objectives:
                    raise StructureValidationError("Unknown learning objective identifier")


def identify_removed_elements(
    request: CurriculumStructureUpdate,
    units: dict,
    topics: dict,
    objectives: dict,
) -> tuple[set[UUID], set[UUID], set[UUID]]:
    """Identify existing elements omitted from the reviewed structure."""

    retained_units = set()
    retained_topics = set()
    retained_objectives = set()

    for unit in request.units:
        retained_units.add(unit.unit_id)

        for topic in unit.topics:
            retained_topics.add(topic.topic_id)

            for objective in topic.objectives:
                retained_objectives.add(objective.objective_id)

    return (
        set(units) - retained_units,
        set(topics) - retained_topics,
        set(objectives) - retained_objectives,
    )


def validate_objective_changes(
    session: Session,
    objective_ids: set[UUID],
) -> None:
    """Prevent removal of objectives with dependent records."""

    if not objective_ids:
        return

    mapping = session.scalar(
        select(SkillMapping.mapping_id).where(SkillMapping.objective_id.in_(objective_ids)).limit(1)
    )

    if mapping is not None:
        raise ProcessingConflictError(
            "Cannot modify or remove objectives with existing skill mappings"
        )

    dependency = session.scalar(
        select(Prerequisite.prerequisite_id)
        .where(
            or_(
                Prerequisite.objective_id.in_(objective_ids),
                Prerequisite.prerequisite_objective_id.in_(objective_ids),
            )
        )
        .limit(1)
    )

    if dependency is not None:
        raise ProcessingConflictError(
            "Cannot modify or remove objectives with existing prerequisites"
        )


def apply_structure_changes(
    session: Session,
    curriculum_id: UUID,
    request: CurriculumStructureUpdate,
    units: dict,
    topics: dict,
    objectives: dict,
) -> None:
    """Insert or update curriculum elements while preserving identifiers."""

    for unit_order, unit_content in enumerate(request.units, start=1):
        unit = units.get(unit_content.unit_id)

        if unit is None:
            unit = Unit(
                unit_id=uuid4(),
                curriculum_id=curriculum_id,
            )
            session.add(unit)

        unit.title = unit_content.title
        unit.description = unit_content.description
        unit.sequence_order = unit_order
        unit.source_references = [
            reference.model_dump(mode="json", exclude_none=True)
            for reference in unit_content.source_references
        ]

        session.flush()

        for topic_order, topic_content in enumerate(unit_content.topics, start=1):
            topic = topics.get(topic_content.topic_id)

            if topic is None:
                topic = Topic(topic_id=uuid4())
                session.add(topic)

            topic.unit_id = unit.unit_id
            topic.title = topic_content.title
            topic.description = topic_content.description
            topic.sequence_order = topic_order
            topic.source_references = [
                reference.model_dump(mode="json", exclude_none=True)
                for reference in topic_content.source_references
            ]

            session.flush()

            for objective_order, objective_content in enumerate(topic_content.objectives, start=1):
                objective = objectives.get(objective_content.objective_id)

                if objective is None:
                    objective = LearningObjective(objective_id=uuid4())
                    session.add(objective)

                objective.topic_id = topic.topic_id
                objective.title = objective_content.title
                objective.description = objective_content.description
                objective.sequence_order = objective_order
                objective.success_criteria = list(objective_content.success_criteria)
                objective.source_references = [
                    reference.model_dump(mode="json", exclude_none=True)
                    for reference in objective_content.source_references
                ]

    session.flush()


def identify_modified_objectives(
    request: CurriculumStructureUpdate,
    objectives: dict,
) -> set[UUID]:
    """Identify objectives whose learning content has changed."""

    modified = set()

    for unit in request.units:
        for topic in unit.topics:
            for content in topic.objectives:
                objective = objectives.get(content.objective_id)

                if objective is None:
                    continue

                if (
                    objective.title != content.title
                    or objective.description != content.description
                    or objective.success_criteria != content.success_criteria
                ):
                    modified.add(objective.objective_id)

    return modified


def update_curriculum_structure(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: CurriculumStructureUpdate,
) -> CurriculumStructureResponse:
    """Save a reviewed curriculum structure atomically."""

    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, request.expected_revision)

        validate_structure_identifiers(request)
        validate_structure_references(session, curriculum_id, request)

        units, topics, objectives = load_structure_entities(session, curriculum_id)

        validate_existing_elements(request, units, topics, objectives)

        removed_units, removed_topics, removed_objectives = identify_removed_elements(
            request, units, topics, objectives
        )

        modified_objectives = identify_modified_objectives(request, objectives)

        validate_objective_changes(
            session,
            removed_objectives | modified_objectives,
        )

        apply_structure_changes(
            session,
            curriculum_id,
            request,
            units,
            topics,
            objectives,
        )

        for objective_id in removed_objectives:
            session.delete(objectives[objective_id])

        session.flush()

        for topic_id in removed_topics:
            session.delete(topics[topic_id])

        session.flush()

        for unit_id in removed_units:
            session.delete(units[unit_id])

        curriculum.draft_revision += 1

        session.flush()

        response = get_curriculum_structure(session, account_id, curriculum_id)

        session.commit()

        return response

    except Exception:
        session.rollback()
        raise
