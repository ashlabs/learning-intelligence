import type { SharedSkillProfile, SharedSkill } from './sharedSkillProfile'

export interface ParentRecommendation {
  skill: SharedSkill
  alignment: 'direct' | 'related'
  action: string
  detail: string
  priority: number
}

/** Use only learner-level evidence and current curriculum mappings. */
export function parentRecommendations(profile: SharedSkillProfile): ParentRecommendation[] {
  const recommendations: ParentRecommendation[] = []
  for (const skill of profile.skills) {
    if (!skill.curriculumCount || skill.state?.criterion_attained_at) continue
    const alignment = skill.directCurriculumCount > 0 ? 'direct' : 'related'
    const opportunities = skill.state?.eligible_opportunity_count ?? 0
    const streak = skill.state?.current_correct_streak ?? 0
    const recommendation = opportunities >= 3 && streak === 0
      ? {
        action: 'Review together',
        detail: 'Review the supporting material or encourage tutoring before fresh independent practice.',
        priority: 0,
      }
      : opportunities > 0
        ? {
          action: 'Encourage continued practice',
          detail: 'Encourage independent practice and check progress toward the skill goal.',
          priority: 1,
        }
        : {
          action: 'Establish a starting point',
          detail: 'Encourage a diagnostic check or independent practice. No eligible practice opportunities are recorded yet.',
          priority: 2,
        }
    recommendations.push({ skill, alignment, ...recommendation })
  }
  return recommendations.sort((a, b) =>
    Number(a.alignment === 'related') - Number(b.alignment === 'related') ||
    a.priority - b.priority ||
    a.skill.skillCode.localeCompare(b.skill.skillCode),
  )
}
