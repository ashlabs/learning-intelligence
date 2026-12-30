import type {
  ClassLearner, CurriculumAssociation, CurriculumProgress, PublishedCurriculum,
} from './api'
import { summarizeObjectiveGoals } from './progressSummary.ts'

export interface ClassAssignmentProgress {
  association: CurriculumAssociation
  published: PublishedCurriculum | null
  progress: CurriculumProgress | null
}

export interface ClassLearnerProgress {
  learner: ClassLearner
  assignments: ClassAssignmentProgress[]
  unavailable: boolean
}

export function curriculumGroupKey(published: PublishedCurriculum) {
  return `${published.curriculum.curriculum_id}:${published.curriculum.draft_revision}`
}

export function classCurriculumGroups(records: ClassLearnerProgress[]) {
  const groups = new Map<string, PublishedCurriculum>()
  for (const record of records) {
    for (const assignment of record.assignments) {
      if (assignment.association.status === 'active' && assignment.published) {
        groups.set(curriculumGroupKey(assignment.published), assignment.published)
      }
    }
  }
  return [...groups.values()].sort((a, b) => a.curriculum.title.localeCompare(b.curriculum.title))
}

export function classProgressMatches(
  progress: CurriculumProgress,
  learnerId: string,
  contextId: string,
  assignment: CurriculumAssociation,
  published: PublishedCurriculum,
) {
  return progress.learner_id === learnerId &&
    progress.context_id === contextId &&
    progress.curriculum_association_id === assignment.curriculum_association_id &&
    progress.curriculum_id === assignment.curriculum_id &&
    progress.curriculum_id === published.curriculum.curriculum_id &&
    progress.curriculum_revision === published.curriculum.draft_revision
}

export function summarizeClassLearner(
  published: PublishedCurriculum,
  progress: CurriculumProgress,
  assignment: CurriculumAssociation,
  today: string,
) {
  const byObjective = new Map(progress.objectives.map((objective) => [objective.objective_id, objective]))
  const units = published.structure.units.map((unit) => ({
    unitId: unit.unit_id,
    title: unit.title,
    milestone: assignment.unit_milestones?.find((milestone) => milestone.unit_id === unit.unit_id)?.target_date,
    summary: summarizeObjectiveGoals(
      unit.topics.flatMap((topic) => topic.objectives.map((objective) => objective.objective_id)),
      byObjective,
    ),
  }))
  const objectives = published.structure.units.flatMap((unit) => unit.topics.flatMap((topic) => topic.objectives))
  const summary = summarizeObjectiveGoals(objectives.map((objective) => objective.objective_id), byObjective)
  const dueUnit = units.filter((unit) => unit.milestone && unit.milestone <= today &&
    unit.summary.directObjectives > unit.summary.counts.reached)
    .sort((a, b) => (a.milestone ?? '').localeCompare(b.milestone ?? ''))[0]

  // One canonical skill may support several objectives; use it only once when
  // identifying an individual practice check-in, and consider direct mappings only.
  const directSkills = new Map<string, { title: string; state: CurriculumProgress['objectives'][number]['direct_skill_progress'][number]['state'] }>()
  for (const objective of objectives) {
    for (const mapping of byObjective.get(objective.objective_id)?.direct_skill_progress ?? []) {
      if (!directSkills.has(mapping.skill_id)) directSkills.set(mapping.skill_id, {
        title: objective.title, state: mapping.state,
      })
    }
  }
  const needsCheckIn = [...directSkills.values()].find(({ state }) =>
    state && !state.criterion_attained_at && state.eligible_opportunity_count >= 3 &&
    state.current_correct_streak < 2,
  )
  const allUnstarted = [...directSkills.values()].every(({ state }) => !state?.total_evidence_count)

  let intervention: { label: string; detail: string; priority: 'review' | 'monitor' | 'none' }
  if (assignment.start_date && assignment.start_date > today) {
    intervention = { label: 'Scheduled', detail: `Starts ${assignment.start_date}.`, priority: 'none' }
  } else if (summary.directObjectives === 0) {
    intervention = { label: 'No direct assessment coverage', detail: 'Review curriculum mappings before interpreting progress.', priority: 'none' }
  } else if (dueUnit) {
    intervention = { label: 'Milestone check-in', detail: `${dueUnit.title}: direct practice goals remain open at the ${dueUnit.milestone} milestone.`, priority: 'review' }
  } else if (summary.counts.reached === summary.directObjectives) {
    intervention = summary.counts.unavailable > 0
      ? { label: 'Progress incomplete', detail: 'Available direct goals are reached. Review missing progress before further decisions.', priority: 'none' }
      : { label: 'Direct goals reached', detail: 'Consider review or reassessment when appropriate.', priority: 'none' }
  } else if (needsCheckIn) {
    intervention = { label: 'Practice check-in', detail: `Review ${needsCheckIn.title}; eligible independent practice has not yet established the criterion.`, priority: 'review' }
  } else if (allUnstarted) {
    intervention = { label: 'Establish a starting point', detail: 'Recommend a diagnostic or initial independent practice.', priority: 'monitor' }
  } else {
    intervention = { label: 'Continue practice', detail: 'Gather more eligible evidence and review the next milestone.', priority: 'monitor' }
  }
  return { summary, units, intervention }
}
