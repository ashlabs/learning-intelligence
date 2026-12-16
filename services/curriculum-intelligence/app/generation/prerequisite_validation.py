"""Deterministic validation of generated prerequisite relationships."""

from collections import Counter
from graphlib import CycleError, TopologicalSorter

from app.generation.validation import (
    CurriculumValidationError,
    validate_references,
)
from app.schemas.prerequisite_generation import (
    PrerequisiteGenerationInput,
    PrerequisiteGenerationOutput,
)


class PrerequisiteCycleError(CurriculumValidationError):
    """Prerequisite graph contains a circular dependency."""

    def __init__(self, cycle: list[str]):
        self.cycle = tuple(cycle)

        super().__init__(f"Cyclic prerequisite dependency: {' -> '.join(cycle)}")


def validate_prerequisite_batch(
    generation_input: PrerequisiteGenerationInput,
    output: PrerequisiteGenerationOutput,
) -> None:
    """Validate objective coverage, dependency integrity and source references."""

    objective_ids = {objective.objective_id for objective in generation_input.objectives}

    if len(objective_ids) != len(generation_input.objectives):
        raise CurriculumValidationError("Duplicate input objective identifiers")

    evidence_ids = {evidence.evidence_id for evidence in generation_input.source_evidence}

    if len(evidence_ids) != len(generation_input.source_evidence):
        raise CurriculumValidationError("Duplicate input evidence identifiers")

    for objective in generation_input.objectives:
        validate_references(
            objective.source_evidence_ids,
            evidence_ids,
        )

    target_ids = generation_input.target_objective_ids

    if len(target_ids) != len(set(target_ids)):
        raise CurriculumValidationError("Duplicate target objective identifiers")

    unknown_targets = set(target_ids) - objective_ids

    if unknown_targets:
        raise CurriculumValidationError(f"Unknown target objectives: {sorted(unknown_targets)}")

    result_ids = [result.objective_id for result in output.results]

    if Counter(result_ids) != Counter(target_ids):
        raise CurriculumValidationError(
            "Missing, duplicate, or unexpected target objective results"
        )

    for result in output.results:
        seen_prerequisites: set[str] = set()

        for prerequisite in result.prerequisites:
            prerequisite_id = prerequisite.prerequisite_objective_id

            if prerequisite_id not in objective_ids:
                raise CurriculumValidationError(
                    f"Unknown prerequisite objective: {prerequisite_id}"
                )

            if prerequisite_id == result.objective_id:
                raise CurriculumValidationError(f"Self-dependency: {result.objective_id}")

            if prerequisite_id in seen_prerequisites:
                raise CurriculumValidationError(
                    "Duplicate prerequisite relationship: "
                    f"{result.objective_id} depends on {prerequisite_id}"
                )

            seen_prerequisites.add(prerequisite_id)

            validate_references(
                prerequisite.source_evidence_ids,
                evidence_ids,
            )

            if prerequisite.provenance_type == "explicit" and not prerequisite.source_evidence_ids:
                raise CurriculumValidationError(
                    "Explicit prerequisite lacks source evidence: "
                    f"{result.objective_id} depends on {prerequisite_id}"
                )


def validate_prerequisite_graph(
    objective_ids: set[str],
    relationships: list[tuple[str, str]],
) -> None:
    """Validate the structural integrity of a complete prerequisite graph."""

    graph = TopologicalSorter()

    for objective_id in sorted(objective_ids):
        graph.add(objective_id)

    seen_relationships: set[tuple[str, str]] = set()

    for objective_id, prerequisite_id in relationships:
        if objective_id not in objective_ids:
            raise CurriculumValidationError(f"Unknown target objective: {objective_id}")

        if prerequisite_id not in objective_ids:
            raise CurriculumValidationError(f"Unknown prerequisite objective: {prerequisite_id}")

        if objective_id == prerequisite_id:
            raise CurriculumValidationError(f"Self-dependency: {objective_id}")

        relationship = (objective_id, prerequisite_id)

        if relationship in seen_relationships:
            raise CurriculumValidationError(
                f"Duplicate prerequisite relationship: {objective_id} depends on {prerequisite_id}"
            )

        seen_relationships.add(relationship)

        graph.add(objective_id, prerequisite_id)

    try:
        graph.prepare()
    except CycleError as error:
        raise PrerequisiteCycleError(error.args[1]) from error


def find_redundant_prerequisites(
    relationships: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Identify direct dependencies with an alternative indirect path.

    The input graph must have passed structural validation.
    Returned relationships are review candidates, not validation failures.
    """

    dependencies: dict[str, set[str]] = {}

    for objective_id, prerequisite_id in relationships:
        dependencies.setdefault(objective_id, set()).add(prerequisite_id)

    redundant_relationships: list[tuple[str, str]] = []

    for objective_id, prerequisite_id in sorted(relationships):
        pending = list(dependencies[objective_id] - {prerequisite_id})
        visited: set[str] = set()

        while pending:
            current_id = pending.pop()

            if current_id == prerequisite_id:
                redundant_relationships.append((objective_id, prerequisite_id))
                break

            if current_id in visited:
                continue

            visited.add(current_id)
            pending.extend(dependencies.get(current_id, set()))

    return redundant_relationships
