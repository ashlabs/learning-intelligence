import type { AssignedCheck } from './assessment'
import type { PublishedCurriculum } from './api'
import { summarizeClassLearner } from './classProgress.ts'
import type { ClassLearnerProgress } from './classProgress'
import { classNavigationRows, navigationMetric, objectiveIdsForSelection } from './curriculumNavigation.ts'
import type { NavigationSelection } from './curriculumNavigation'

export function teacherProgressRows(records: ClassLearnerProgress[], published: PublishedCurriculum,
  selection: NavigationSelection | null, today: string) {
  const objectiveIds = objectiveIdsForSelection(published, selection)
  return classNavigationRows(records, published).map((row) => ({
    ...row,
    analysis: row.progress && row.entry?.published
      ? summarizeClassLearner(row.entry.published, row.progress, row.entry.association, today) : null,
    metric: navigationMetric(objectiveIds, [row.progress]),
  }))
}

export type TeacherProgressRow = ReturnType<typeof teacherProgressRows>[number]

export function teacherProgressSummary(rows: TeacherProgressRow[]) {
  return {
    available: rows.filter((row) => row.status === 'ready').length,
    unavailable: rows.filter((row) => row.status === 'unavailable').length,
    notAssigned: rows.filter((row) => row.status === 'not_assigned').length,
    otherRevision: rows.filter((row) => row.status === 'different_revision').length,
    reached: rows.reduce((sum, row) => sum + row.metric.reached, 0),
    total: rows.reduce((sum, row) => sum + row.metric.total, 0),
    checkIns: rows.filter((row) => row.analysis?.intervention.priority === 'review').length,
  }
}

export interface TeacherMilestone {
  selection: NavigationSelection
  title: string
  date: string
  learners: number
  reached: number
  total: number
  unavailable: number
}

export function teacherMilestones(rows: TeacherProgressRow[], published: PublishedCurriculum, today: string) {
  const groups = new Map<string, TeacherMilestone>()
  for (const row of rows) {
    // Only the current, scope-checked, unambiguous learner/curriculum records
    // can contribute. Missing progress cannot be interpreted as an open goal.
    if (row.status !== 'ready' || !row.progress || !row.entry) continue
    const association = row.entry.association
    const add = (selection: NavigationSelection, title: string, date?: string | null) => {
      if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return
      const key = `${selection.kind}:${selection.id}:${date}`
      const group = groups.get(key) ?? { selection, title, date, learners: 0, reached: 0, total: 0, unavailable: 0 }
      const metric = navigationMetric(objectiveIdsForSelection(published, selection), [row.progress])
      group.learners += 1
      group.reached += metric.reached
      group.total += metric.total
      group.unavailable += metric.unavailable
      groups.set(key, group)
    }
    add({ kind: 'curriculum', id: published.curriculum.curriculum_id }, 'Curriculum target', association.end_date)
    for (const unit of published.structure.units) {
      add({ kind: 'unit', id: unit.unit_id }, unit.title,
        association.unit_milestones?.find((milestone) => milestone.unit_id === unit.unit_id)?.target_date)
    }
  }
  const sorted = [...groups.values()].sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title))
  return {
    upcoming: sorted.filter((item) => item.date >= today),
    pastOpen: sorted.filter((item) => item.date < today && item.total > item.reached),
  }
}

export function filterTeacherRows(rows: TeacherProgressRow[], name: string, checkInsOnly: boolean) {
  const query = name.trim().toLocaleLowerCase()
  return rows.filter((row) => (!checkInsOnly || row.analysis?.intervention.priority === 'review') &&
    (!query || row.learner.display_name.toLocaleLowerCase().includes(query)))
    .sort((a, b) => Number(b.analysis?.intervention.priority === 'review') -
      Number(a.analysis?.intervention.priority === 'review') ||
      a.learner.display_name.localeCompare(b.learner.display_name))
}

export function teacherCheckSummary(entries: { recipient: { revision: number }; checks: AssignedCheck[] | null }[]) {
  const current = entries.flatMap(({ recipient, checks }) =>
    (checks ?? []).filter((check) => !check.closed_at && check.current_revision &&
      check.curriculum_revision === recipient.revision))
  return {
    open: current.length,
    checked: current.reduce((sum, check) => sum + check.checked, 0),
    targets: current.reduce((sum, check) => sum + check.targets.length, 0),
    unavailable: entries.filter((entry) => entry.checks === null).length,
  }
}
