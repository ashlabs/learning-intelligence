import type { CurriculumEntry, CurriculumProgress, Learner, LearningContext } from './api'
import type { AssignedCheck } from './assessment'
import type { HomeCurriculum } from './learnerHome'
import { verifiedHomeProjection } from './learnerHome.ts'
import type { NavigationSelection } from './curriculumNavigation'
import { navigationMetric, objectiveIdsForSelection } from './curriculumNavigation.ts'
import { parentRecommendations } from './parentRecommendations.ts'
import type { SharedSkillProfile } from './sharedSkillProfile'

export function selectLinkedLearner(learners: Learner[], selectedId: string | null) {
  return learners.find((learner) => learner.learner_id === selectedId) ??
    learners.find((learner) => learner.status === 'active') ?? learners[0] ?? null
}

export interface ParentCoverageBatch {
  context: LearningContext
  entries: CurriculumEntry[] | null
}

export function parentCoverage(learnerId: string, batches: ParentCoverageBatch[]) {
  const candidates: HomeCurriculum[] = []
  let incomplete = false
  for (const { context, entries } of batches) {
    if (context.status !== 'active') continue
    if (context.learner_id !== learnerId || entries === null) {
      incomplete = true
      continue
    }
    for (const { association, published } of entries) {
      if (association.status !== 'active') continue
      if (!published || association.learning_context_id !== context.context_id ||
        association.curriculum_id !== published.curriculum.curriculum_id) {
        incomplete = true
        continue
      }
      candidates.push({ context, association, published })
    }
  }
  const counts = new Map<string, number>()
  for (const { association } of candidates) counts.set(association.curriculum_association_id,
    (counts.get(association.curriculum_association_id) ?? 0) + 1)
  const curricula = candidates.filter(({ association }) => counts.get(association.curriculum_association_id) === 1)
  return { curricula, incomplete: incomplete || curricula.length !== candidates.length }
}

export function currentParentRecommendations(profile: SharedSkillProfile, curricula: HomeCurriculum[], today: string) {
  // Preserve the existing recommendation policy, but defer scheduled curricula
  // until their start date. Do not treat related mappings as direct.
  const started = curricula.filter(({ association }) => !association.start_date || association.start_date <= today)
  const skills = profile.skills.map((skill) => {
    const alignments = skill.curricula.filter((alignment) => started.some(({ published, context }) =>
      alignment.curriculumId === published.curriculum.curriculum_id &&
      alignment.revision === published.curriculum.draft_revision && alignment.contexts.includes(context.display_name)))
    return { ...skill, curricula: alignments,
      curriculumCount: new Set(alignments.map((alignment) => alignment.curriculumId)).size,
      directCurriculumCount: new Set(alignments.filter((alignment) => alignment.directObjectives > 0)
        .map((alignment) => alignment.curriculumId)).size }
  })
  return parentRecommendations({ ...profile, skills })
}

export interface ParentMilestone {
  curriculum: HomeCurriculum
  selection: NavigationSelection
  title: string
  date: string
  metric: ReturnType<typeof navigationMetric>
  available: boolean
}

export function parentMilestones(learnerId: string, curricula: HomeCurriculum[],
  projections: Readonly<Record<string, CurriculumProgress>>, today: string) {
  const items: ParentMilestone[] = []
  for (const curriculum of curricula) {
    const { association, published, context } = curriculum
    if (context.learner_id !== learnerId || context.status !== 'active' || association.status !== 'active' ||
      association.learning_context_id !== context.context_id ||
      association.curriculum_id !== published.curriculum.curriculum_id) continue
    const progress = verifiedHomeProjection(learnerId, curriculum, projections[association.curriculum_association_id])
    const add = (selection: NavigationSelection, title: string, date?: string | null) => {
      if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return
      items.push({ curriculum, selection, title, date,
        metric: navigationMetric(objectiveIdsForSelection(published, selection), [progress]), available: Boolean(progress) })
    }
    add({ kind: 'curriculum', id: published.curriculum.curriculum_id }, 'Curriculum target', association.end_date)
    for (const unit of published.structure.units) {
      add({ kind: 'unit', id: unit.unit_id }, unit.title,
        association.unit_milestones?.find((milestone) => milestone.unit_id === unit.unit_id)?.target_date)
    }
  }
  items.sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title))
  return {
    upcoming: items.filter((item) => item.date >= today),
    pastOpen: items.filter((item) => item.date < today && item.available && item.metric.total > item.metric.reached),
  }
}

export interface ParentCheckBatch {
  curriculum: HomeCurriculum
  checks: AssignedCheck[] | null
}

export function parentCheckGroups(batches: ParentCheckBatch[]) {
  const current: { curriculum: HomeCurriculum; check: AssignedCheck }[] = []
  const history: { curriculum: HomeCurriculum; check: AssignedCheck }[] = []
  for (const { curriculum, checks } of batches) {
    for (const check of checks ?? []) {
      const currentRevision = check.current_revision && check.curriculum_revision === curriculum.published.curriculum.draft_revision
      const entry = { curriculum, check: { ...check, current_revision: currentRevision } }
      if (!check.closed_at && currentRevision) {
        current.push(entry)
      } else history.push(entry)
    }
  }
  const newest = (a: { check: AssignedCheck }, b: { check: AssignedCheck }) => b.check.assigned_at.localeCompare(a.check.assigned_at)
  return { current: current.sort(newest), history: history.sort(newest),
    unavailable: batches.filter((batch) => batch.checks === null).length }
}
