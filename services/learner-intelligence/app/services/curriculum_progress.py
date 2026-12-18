"""Project canonical skill state onto published curriculum objectives."""

from collections.abc import Iterable

from app.integrations.curriculum_intelligence import AssociatedCurriculum
from app.schemas.curriculum_progress import (
    CurriculumProgressResponse,
    MappedSkillProgress,
    ObjectiveProgress,
)
from app.schemas.learner_skill_state import LearnerSkillStateResponse


def project_curriculum_progress(
    associated: AssociatedCurriculum,
    states: Iterable[LearnerSkillStateResponse],
) -> CurriculumProgressResponse:
    states_by_code = {}
    states_by_id = {}

    for state in states:
        if state.learner_id != associated.learner_id:
            raise ValueError("Learner identity mismatch")

        states_by_code[state.skill_code] = state
        states_by_id[state.skill_id] = state

    objectives = []

    for objective in associated.published.skill_mappings.objectives:
        direct = []
        partial = []

        if objective.resolution_status == "mapped":
            for mapping in objective.mappings:
                if (
                    mapping.review_status != "approved"
                    or mapping.skill_status != "active"
                    or mapping.alignment_type not in {"direct", "partial"}
                ):
                    continue

                state = states_by_code.get(mapping.skill_code)
                state_by_id = states_by_id.get(mapping.skill_id)

                if state is not state_by_id:
                    raise ValueError("Canonical skill identity mismatch")

                progress = MappedSkillProgress(
                    mapping_id=mapping.mapping_id,
                    skill_id=mapping.skill_id,
                    skill_code=mapping.skill_code,
                    state=state,
                )

                if mapping.alignment_type == "direct":
                    direct.append(progress)
                else:
                    partial.append(progress)

        if direct and partial:
            coverage = "mixed"
        elif direct:
            coverage = "direct"
        elif partial:
            coverage = "partial"
        else:
            coverage = "unavailable"

        objectives.append(
            ObjectiveProgress(
                objective_id=objective.objective_id,
                resolution_status=objective.resolution_status,
                coverage_status=coverage,
                direct_skill_progress=direct,
                partial_skill_progress=partial,
            )
        )

    return CurriculumProgressResponse(
        learner_id=associated.learner_id,
        context_id=associated.association.learning_context_id,
        curriculum_association_id=(associated.association.curriculum_association_id),
        curriculum_id=associated.published.curriculum.curriculum_id,
        curriculum_revision=associated.published.curriculum.draft_revision,
        association_status=associated.association.status,
        curriculum_status=associated.published.curriculum.status,
        objectives=objectives,
    )
