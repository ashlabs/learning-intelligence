"""Deterministic validation of canonical skill mapping proposals."""

from collections import Counter

from app.generation.validation import CurriculumValidationError
from app.models.skill_mapping import AlignmentType
from app.schemas.skill_mapping_generation import (
    ObjectiveSkillMappingResult,
    SkillMappingGenerationInput,
    SkillMappingGenerationOutput,
)


def has_assessable_alignment(result: ObjectiveSkillMappingResult) -> bool:
    """Determine whether a proposed alignment is direct or partial."""
    return any(
        mapping.alignment_type in {AlignmentType.DIRECT, AlignmentType.PARTIAL}
        for mapping in result.mappings
    )


def reconcile_skill_mapping_resolutions(
    output: SkillMappingGenerationOutput,
) -> tuple[SkillMappingGenerationOutput, list[dict]]:
    """Flag contradictory resolution labels for human review, retaining all proposals."""
    reconciled = output.model_copy(deep=True)
    corrections = []

    for result in reconciled.results:
        has_alignment = has_assessable_alignment(result)

        if result.suggested_resolution == "mapped" and not has_alignment:
            reason = "Mapped objective has no direct or partial alignment."
        elif result.suggested_resolution == "unsupported" and has_alignment:
            reason = "Unsupported objective has a direct or partial alignment."
        else:
            continue

        corrections.append(
            {
                "type": "inconsistent_resolution_flagged",
                "objective_id": result.objective_id,
                "original_resolution": result.suggested_resolution,
                "corrected_resolution": "ambiguous",
                "reason": reason,
            }
        )

        result.suggested_resolution = "ambiguous"
        result.resolution_rationale = (
            f"{reason} Human review required. Original rationale: {result.resolution_rationale}"
        )

    return reconciled, corrections


def validate_skill_mapping_input(
    generation_input: SkillMappingGenerationInput,
) -> None:
    """Validate uniqueness of identifiers in the input catalog."""

    objective_ids = [objective.objective_id for objective in generation_input.objectives]

    skill_codes = [skill.skill_code for skill in generation_input.canonical_skills]

    if len(objective_ids) != len(set(objective_ids)):
        raise CurriculumValidationError("Duplicate objective identifiers")

    if len(skill_codes) != len(set(skill_codes)):
        raise CurriculumValidationError("Duplicate canonical skill codes")


def validate_skill_mapping_batch(
    generation_input: SkillMappingGenerationInput,
    output: SkillMappingGenerationOutput,
) -> None:
    """Validate objective coverage and mapping consistency."""

    validate_skill_mapping_input(generation_input)

    expected_ids = [objective.objective_id for objective in generation_input.objectives]

    actual_ids = [result.objective_id for result in output.results]

    if Counter(expected_ids) != Counter(actual_ids):
        raise CurriculumValidationError("Missing, duplicate, or unexpected objective results")

    valid_codes = {skill.skill_code for skill in generation_input.canonical_skills}

    for result in output.results:
        seen = set()

        for mapping in result.mappings:
            if mapping.skill_code not in valid_codes:
                raise CurriculumValidationError(f"Unknown canonical skill: {mapping.skill_code}")

            if mapping.skill_code in seen:
                raise CurriculumValidationError(
                    f"Duplicate skill mapping: {result.objective_id}, {mapping.skill_code}"
                )

            seen.add(mapping.skill_code)

        has_alignment = has_assessable_alignment(result)

        if result.suggested_resolution == "mapped" and not has_alignment:
            raise CurriculumValidationError("Mapped objective requires direct or partial alignment")

        if result.suggested_resolution == "unsupported" and has_alignment:
            raise CurriculumValidationError(
                "Unsupported objective cannot have direct or partial alignment"
            )
