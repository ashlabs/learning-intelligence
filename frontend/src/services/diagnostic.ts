import type { CurriculumProgress, PublishedCurriculum } from './api'
import type { PracticeTarget } from '../components/PracticePanel'

export function buildDiagnosticPlan(
  progress: CurriculumProgress,
  published: PublishedCurriculum,
) {
  const objectives = published.structure.units.flatMap((unit) =>
    unit.topics.flatMap((topic) => topic.objectives),
  )
  const byObjective = new Map(progress.objectives.map((objective) => [objective.objective_id, objective]))
  const targets = new Map<string, PracticeTarget>()
  let supportedObjectives = 0

  for (const objective of objectives) {
    const mapped = byObjective.get(objective.objective_id)
    if (mapped && (mapped.direct_skill_progress.length || mapped.partial_skill_progress.length)) {
      supportedObjectives += 1
    }
  }

  // A canonical skill is checked once; prefer full alignment over related skills.
  for (const alignment of ['Direct', 'Partial'] as const) {
    for (const objective of objectives) {
      const mapped = byObjective.get(objective.objective_id)
      const skills = alignment === 'Direct'
        ? mapped?.direct_skill_progress : mapped?.partial_skill_progress
      for (const skill of skills ?? []) {
        if (targets.has(skill.skill_id)) continue
        targets.set(skill.skill_id, {
          objectiveId: objective.objective_id,
          objectiveTitle: objective.title,
          skillId: skill.skill_id,
          skillCode: skill.skill_code,
          alignment,
        })
      }
    }
  }

  return {
    targets: [...targets.values()],
    unsupportedObjectives: objectives.length - supportedObjectives,
  }
}
