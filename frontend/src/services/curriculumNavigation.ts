import type { CurriculumAssociation, CurriculumProgress, PublishedCurriculum } from './api'
import { summarizeObjectiveGoals, objectiveGoalProgress, OBJECTIVE_PROGRESS_LABELS } from './progressSummary.ts'

export type NavigationKind = 'curriculum' | 'unit' | 'topic' | 'objective'
export interface NavigationSelection {
  kind: NavigationKind
  id: string
}
export interface NavigationMetric {
  reached: number
  total: number
  unavailable: number
  related: number
  unsupported: number
}
export interface CurriculumNavigationNode extends NavigationSelection {
  title: string
  metric: NavigationMetric
  target?: string
  detail?: string
  children: CurriculumNavigationNode[]
}
export interface CurriculumNavigationGroup {
  key: string
  context: string
  root: CurriculumNavigationNode
}

export function objectiveIdsForSelection(published: PublishedCurriculum, selection?: NavigationSelection | null): string[] {
  const units = published.structure.units
  const ids = units.flatMap((unit) => {
    if (selection?.kind === 'unit' && unit.unit_id !== selection.id) return []
    return unit.topics.flatMap((topic) => {
      if (selection?.kind === 'topic' && topic.topic_id !== selection.id) return []
      return topic.objectives.flatMap((objective) =>
        selection?.kind === 'objective' && objective.objective_id !== selection.id ? [] : [objective.objective_id])
    })
  })
  if (selection?.kind === 'curriculum' && selection.id !== published.curriculum.curriculum_id) return []
  return [...new Set(ids)]
}

export function navigationMetric(
  ids: string[],
  projections: readonly (CurriculumProgress | null)[],
): NavigationMetric {
  const metric: NavigationMetric = { reached: 0, total: 0, unavailable: 0, related: 0, unsupported: 0 }
  // A missing projection contributes no denominator. A returned objective with
  // direct mappings but no skill evidence remains a valid, not-started goal.
  for (const progress of projections.length ? projections : [null]) {
    const summary = summarizeObjectiveGoals(ids, new Map(
      progress?.objectives.map((objective) => [objective.objective_id, objective]),
    ))
    metric.reached += summary.counts.reached
    metric.total += summary.directObjectives
    metric.unavailable += summary.counts.unavailable
    metric.related += summary.counts.related_only
    metric.unsupported += summary.counts.unmapped
  }
  return metric
}

export function targetLabel(dates: readonly (string | null | undefined)[]): string | undefined {
  const supplied = dates.filter((date): date is string => Boolean(date))
  if (!supplied.length) return undefined
  if (new Set(supplied).size !== 1 || supplied.length !== dates.length) return 'Targets vary'
  return `Target: ${supplied[0]}`
}

export function buildCurriculumNavigation(
  published: PublishedCurriculum,
  projections: readonly (CurriculumProgress | null)[],
  associations: readonly CurriculumAssociation[],
  teacher = false,
): CurriculumNavigationNode {
  function node(kind: NavigationKind, id: string, title: string, children: CurriculumNavigationNode[],
    target?: string): CurriculumNavigationNode {
    const ids = objectiveIdsForSelection(published, { kind, id })
    const metric = navigationMetric(ids, projections)
    let detail: string | undefined
    if (!teacher && kind === 'objective' && projections.length === 1 && projections[0]) {
      const result = projections[0].objectives.find((objective) => objective.objective_id === id)
      const goal = objectiveGoalProgress(result)
      detail = OBJECTIVE_PROGRESS_LABELS[goal.status]
      if (goal.directGoals === 1 && goal.status !== 'reached' && result) {
        const state = result.direct_skill_progress[0]?.state
        if (state && goal.status === 'in_progress') {
          detail = `Practice goal: ${Math.min(3, state.current_correct_streak)}/3`
        }
      }
    }
    return { kind, id, title, metric, target, detail, children }
  }
  return node('curriculum', published.curriculum.curriculum_id, published.curriculum.title,
    published.structure.units.map((unit) => node('unit', unit.unit_id, unit.title,
      unit.topics.map((topic) => node('topic', topic.topic_id, topic.title,
        topic.objectives.map((objective) => node('objective', objective.objective_id, objective.title, [])),
      )),
      targetLabel(associations.map((association) =>
        association.unit_milestones?.find((milestone) => milestone.unit_id === unit.unit_id)?.target_date)),
    )),
    targetLabel(associations.map((association) => association.end_date)),
  )
}

// Match only one active assignment with the same published revision.
// Retain unavailable records without treating them as wrong answers.
export function classNavigationRows(
  records: import('./classProgress').ClassLearnerProgress[],
  published: PublishedCurriculum,
) {
  return records.map((record) => {
    const active = record.assignments.filter((assignment) => assignment.association.status === 'active')
    const matches = active.filter((item) =>
      item.published?.curriculum.curriculum_id === published.curriculum.curriculum_id &&
      item.published.curriculum.draft_revision === published.curriculum.draft_revision)
    const entry = matches.length === 1 ? matches[0] : undefined
    const unknown = record.unavailable || matches.length > 1 ||
      active.some((item) => item.association.curriculum_id === published.curriculum.curriculum_id && !item.published)
    const candidate = !unknown ? entry?.progress : null
    const progress = candidate && entry && candidate.learner_id === record.learner.learner_id &&
      candidate.context_id === entry.association.learning_context_id &&
      candidate.curriculum_association_id === entry.association.curriculum_association_id &&
      candidate.curriculum_id === entry.association.curriculum_id &&
      candidate.curriculum_id === published.curriculum.curriculum_id &&
      candidate.curriculum_revision === published.curriculum.draft_revision ? candidate : null
    const status = progress ? 'ready' as const
      : unknown || entry ? 'unavailable' as const
        : active.some((item) => item.association.curriculum_id === published.curriculum.curriculum_id)
          ? 'different_revision' as const : 'not_assigned' as const
    return { learner: record.learner, entry, progress, status }
  })
}

export function findNavigationNode(
  node: CurriculumNavigationNode,
  selection: NavigationSelection,
): CurriculumNavigationNode | undefined {
  if (node.kind === selection.kind && node.id === selection.id) return node
  for (const child of node.children) {
    const match = findNavigationNode(child, selection)
    if (match) return match
  }
  return undefined
}
