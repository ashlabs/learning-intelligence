import type { MappedSkillProgress, ObjectiveProgress } from './api'

export const OBJECTIVE_PROGRESS_LABELS = {
  reached: 'Direct goals reached',
  in_progress: 'Practice started',
  not_started: 'Not started',
  related_only: 'Related skills only',
  unmapped: 'Not yet supported',
  unavailable: 'Progress unavailable',
} as const

export type ObjectiveGoalStatus = keyof typeof OBJECTIVE_PROGRESS_LABELS

export interface ObjectiveGoalProgress {
  status: ObjectiveGoalStatus
  directGoals: number
  reachedDirectGoals: number
}

export interface ObjectiveProgressSummary {
  total: number
  directObjectives: number
  counts: Record<ObjectiveGoalStatus, number>
}

function uniqueSkills(mappings: MappedSkillProgress[]) {
  return [...new Map(mappings.map((mapping) => [mapping.skill_id, mapping])).values()]
}

// A canonical-skill practice goal is evidence, not a declaration of full
// objective mastery. Partial mappings never enter the direct denominator.
export function objectiveGoalProgress(result?: ObjectiveProgress): ObjectiveGoalProgress {
  if (!result) {
    return { status: 'unavailable', directGoals: 0, reachedDirectGoals: 0 }
  }

  const direct = uniqueSkills(result.direct_skill_progress)
  if (!direct.length) {
    return {
      status: result.partial_skill_progress.length ? 'related_only' : 'unmapped',
      directGoals: 0,
      reachedDirectGoals: 0,
    }
  }

  const reachedDirectGoals = direct.filter(({ state }) =>
    Boolean(state?.criterion_attained_at),
  ).length
  const started = direct.some(({ state }) => Boolean(
    state?.total_evidence_count || state?.criterion_attained_at,
  ))
  return {
    status: reachedDirectGoals === direct.length ? 'reached' : started ? 'in_progress' : 'not_started',
    directGoals: direct.length,
    reachedDirectGoals,
  }
}

export function summarizeObjectiveGoals(
  objectiveIds: string[],
  byObjective: ReadonlyMap<string, ObjectiveProgress>,
): ObjectiveProgressSummary {
  const counts: ObjectiveProgressSummary['counts'] = {
    reached: 0,
    in_progress: 0,
    not_started: 0,
    related_only: 0,
    unmapped: 0,
    unavailable: 0,
  }

  const uniqueIds = new Set(objectiveIds)
  for (const objectiveId of uniqueIds) {
    counts[objectiveGoalProgress(byObjective.get(objectiveId)).status] += 1
  }

  return {
    total: uniqueIds.size,
    directObjectives: counts.reached + counts.in_progress + counts.not_started,
    counts,
  }
}
