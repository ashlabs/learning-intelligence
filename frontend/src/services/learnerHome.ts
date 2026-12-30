import type { CurriculumAssociation, CurriculumProgress, LearningContext, PublishedCurriculum } from './api'
import type { AssignedCheck, PracticeHistoryEntry } from './assessment'
import type { PracticeTarget } from '../components/PracticePanel'
import { buildPlanCandidates, buildLearningPlan } from './learningPlan.ts'
import type { LearningPlanItem, PlanCandidate } from './learningPlan'
import { assignedCheckPlan } from './assignedChecks.ts'
import type { SharedSkillProfile } from './sharedSkillProfile'

export interface HomeCurriculum {
  context: LearningContext
  association: CurriculumAssociation
  published: PublishedCurriculum
}

export type HomeActivity =
  | { kind: 'practice' | 'study'; target: PracticeTarget }
  | { kind: 'assigned-check'; checkId: string }
  | { kind: 'history' }

export interface HomeRecommendation {
  curriculum: HomeCurriculum
  item: LearningPlanItem
}

export interface HomeCheck {
  curriculum: HomeCurriculum
  check: AssignedCheck
}
export interface HomeHistory {
  curriculum: HomeCurriculum
  entry: PracticeHistoryEntry
}

export function verifiedHomeProjection(
  learnerId: string,
  curriculum: HomeCurriculum,
  projection: CurriculumProgress | null | undefined,
) {
  const { context, association, published } = curriculum
  return projection && context.learner_id === learnerId && context.status === 'active' && association.status === 'active' &&
    association.learning_context_id === context.context_id &&
    association.curriculum_id === published.curriculum.curriculum_id &&
    projection.learner_id === learnerId && projection.context_id === context.context_id &&
    projection.curriculum_association_id === association.curriculum_association_id &&
    projection.curriculum_id === published.curriculum.curriculum_id &&
    projection.curriculum_revision === published.curriculum.draft_revision ? projection : null
}

export function localDate() {
  const date = new Date()
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

export function homeRecommendation(
  learnerId: string,
  curricula: HomeCurriculum[],
  projections: Readonly<Record<string, CurriculumProgress>>,
  profile: SharedSkillProfile | null,
  today: string,
): HomeRecommendation | null {
  const candidates: PlanCandidate[] = []
  const source = new Map<PracticeTarget, HomeCurriculum>()
  const attained = new Set(profile?.skills.filter((skill) => skill.state?.criterion_attained_at).map((skill) => skill.skillId))
  for (const curriculum of curricula) {
    if (curriculum.association.start_date && curriculum.association.start_date > today) continue
    const progress = verifiedHomeProjection(learnerId, curriculum, projections[curriculum.association.curriculum_association_id])
    if (!progress) continue
    for (const candidate of buildPlanCandidates(curriculum.published, progress, curriculum.association.unit_milestones ?? []).pending) {
      if (attained.has(candidate.target.skillId)) continue
      source.set(candidate.target, curriculum)
      candidates.push({ ...candidate, order: candidates.length })
    }
  }
  // Use the existing evidence-based plan ordering. Do not request predictions on
  // the home page; revision-matched pace estimates remain in the curriculum plan.
  const item = buildLearningPlan(candidates, new Map())[0]
  if (!item) return null
  const curriculum = source.get(item.target)
  return curriculum ? { curriculum, item } : null
}

export function directSkillSummary(profile: SharedSkillProfile | null) {
  if (!profile) return null
  const direct = profile.skills.filter((skill) => skill.directCurriculumCount > 0)
  const reached = direct.filter((skill) => Boolean(skill.state?.criterion_attained_at)).length
  return {
    total: direct.length, reached, remaining: direct.length - reached,
    withEvidence: direct.filter((skill) => Boolean(skill.state?.total_evidence_count || skill.state?.criterion_attained_at)).length,
  }
}

export function actionableHomeCheck(check: AssignedCheck, revision: number) {
  return assignedCheckPlan(check, revision).targets.length > 0
}

export function latestHomeHistory(history: HomeHistory[]) {
  return [...history].filter(({ entry }) => Number.isFinite(Date.parse(entry.submitted_at)))
    .sort((a, b) => Date.parse(b.entry.submitted_at) - Date.parse(a.entry.submitted_at))[0] ?? null
}

// A dashboard suggestion is never an authorization or a cached answer.
// Rebuild the target from the freshly loaded published curriculum projection.
export function resolveHomeTarget(
  published: PublishedCurriculum,
  progress: CurriculumProgress,
  requested: PracticeTarget,
): PracticeTarget | null {
  if (progress.curriculum_id !== published.curriculum.curriculum_id ||
    progress.curriculum_revision !== published.curriculum.draft_revision) return null
  const objective = published.structure.units.flatMap((unit) =>
    unit.topics.flatMap((topic) => topic.objectives)).find((item) => item.objective_id === requested.objectiveId)
  const result = progress.objectives.find((item) => item.objective_id === requested.objectiveId)
  if (!objective || !result) return null
  const mappings = requested.alignment === 'Direct' ? result.direct_skill_progress : result.partial_skill_progress
  const mapping = mappings.find((item) => item.skill_id === requested.skillId && item.skill_code === requested.skillCode)
  return mapping ? {
    objectiveId: objective.objective_id, objectiveTitle: objective.title,
    skillId: mapping.skill_id, skillCode: mapping.skill_code, alignment: requested.alignment,
  } : null
}
