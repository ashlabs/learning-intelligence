import type { CurriculumProgress, LearnerCanonicalSkillState } from './api'
import type { CanonicalSkill } from './curriculum'

export interface CurriculumSkillScope {
  associationId: string
  contextId: string
  curriculumId: string
  revision: number
  title: string
  contextName: string
}

export interface ScopedCurriculumProgress {
  scope: CurriculumSkillScope
  progress: CurriculumProgress
}

export interface SkillCurriculumAlignment {
  curriculumId: string
  revision: number
  title: string
  contexts: string[]
  directObjectives: number
  relatedObjectives: number
}

export interface SharedSkill {
  skillId: string
  skillCode: string
  skillName: string
  state: LearnerCanonicalSkillState | null
  curricula: SkillCurriculumAlignment[]
  curriculumCount: number
  directCurriculumCount: number
}

export interface SharedSkillProfile {
  skills: SharedSkill[]
  goalsReached: number
  sharedSkills: number
  sharedDirectGoalsReached: number
}

export function verifyCurriculumProgressScope(
  learnerId: string,
  scope: CurriculumSkillScope,
  progress: CurriculumProgress,
) {
  if (
    progress.learner_id !== learnerId ||
    progress.context_id !== scope.contextId ||
    progress.curriculum_association_id !== scope.associationId ||
    progress.curriculum_id !== scope.curriculumId ||
    progress.curriculum_revision !== scope.revision
  ) {
    throw new Error('Curriculum progress scope mismatch.')
  }
}

type AlignmentAccumulator = {
  curriculumId: string
  revision: number
  title: string
  contexts: Set<string>
  direct: Set<string>
  related: Set<string>
}

type SkillAccumulator = {
  skillId: string
  skillCode: string
  state: LearnerCanonicalSkillState | null
  alignments: Map<string, AlignmentAccumulator>
}

// Canonical state is learner-level. Curriculum projections identify where
// it applies; never aggregate their repeated state or evidence counts.
export function buildSharedSkillProfile(
  learnerId: string,
  states: LearnerCanonicalSkillState[],
  catalogue: CanonicalSkill[],
  projections: ScopedCurriculumProgress[],
): SharedSkillProfile {
  const bySkill = new Map<string, SkillAccumulator>()
  const codeToId = new Map<string, string>()
  const definitions = new Map(catalogue.map((skill) => [skill.skill_id, skill]))

  function register(skillId: string, skillCode: string): SkillAccumulator {
    const existingId = codeToId.get(skillCode)
    const definition = definitions.get(skillId)
    const existing = bySkill.get(skillId)
    if (
      (existingId && existingId !== skillId) ||
      (existing && existing.skillCode !== skillCode) ||
      (definition && definition.skill_code !== skillCode)
    ) {
      throw new Error('Inconsistent canonical skill identity.')
    }

    if (existing) return existing
    const entry: SkillAccumulator = {
      skillId,
      skillCode,
      state: null,
      alignments: new Map(),
    }
    bySkill.set(skillId, entry)
    codeToId.set(skillCode, skillId)
    return entry
  }

  for (const state of states) {
    if (state.learner_id !== learnerId) throw new Error('Learner skill scope mismatch.')
    const entry = register(state.skill_id, state.skill_code)
    if (entry.state !== null) throw new Error('Duplicate canonical skill state.')
    entry.state = state
  }

  for (const { scope, progress } of projections) {
    verifyCurriculumProgressScope(learnerId, scope, progress)
    const key = `${scope.curriculumId}:${scope.revision}`
    for (const objective of progress.objectives) {
      for (const [alignment, mappings] of [
        ['direct', objective.direct_skill_progress],
        ['related', objective.partial_skill_progress],
      ] as const) {
        for (const mapping of mappings) {
          const entry = register(mapping.skill_id, mapping.skill_code)
          let curriculum = entry.alignments.get(key)
          if (!curriculum) {
            curriculum = {
              curriculumId: scope.curriculumId,
              revision: scope.revision,
              title: scope.title,
              contexts: new Set(),
              direct: new Set(),
              related: new Set(),
            }
            entry.alignments.set(key, curriculum)
          }
          curriculum.contexts.add(scope.contextName)
          if (alignment === 'direct') {
            curriculum.direct.add(objective.objective_id)
            curriculum.related.delete(objective.objective_id)
          } else if (!curriculum.direct.has(objective.objective_id)) {
            curriculum.related.add(objective.objective_id)
          }
        }
      }
    }
  }

  const skills: SharedSkill[] = [...bySkill.values()].map((entry) => {
    const curricula: SkillCurriculumAlignment[] = [...entry.alignments.values()]
      .map((alignment) => ({
        curriculumId: alignment.curriculumId,
        revision: alignment.revision,
        title: alignment.title,
        contexts: [...alignment.contexts].sort(),
        directObjectives: alignment.direct.size,
        relatedObjectives: alignment.related.size,
      }))
      .sort((a, b) => a.title.localeCompare(b.title) || a.revision - b.revision)
    return {
      skillId: entry.skillId,
      skillCode: entry.skillCode,
      skillName: definitions.get(entry.skillId)?.name ?? entry.skillCode,
      state: entry.state,
      curricula,
      curriculumCount: new Set(curricula.map((curriculum) => curriculum.curriculumId)).size,
      directCurriculumCount: new Set(
        curricula.filter((curriculum) => curriculum.directObjectives > 0)
          .map((curriculum) => curriculum.curriculumId),
      ).size,
    }
  }).sort((a, b) => a.skillCode.localeCompare(b.skillCode))

  return {
    skills,
    goalsReached: skills.filter((skill) => Boolean(skill.state?.criterion_attained_at)).length,
    sharedSkills: skills.filter((skill) => skill.curriculumCount > 1).length,
    sharedDirectGoalsReached: skills.filter((skill) =>
      Boolean(skill.state?.criterion_attained_at) && skill.directCurriculumCount > 1,
    ).length,
  }
}
