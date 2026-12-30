import test from 'node:test'
import assert from 'node:assert/strict'
import { parentRecommendations } from '../src/services/parentRecommendations.ts'
import { buildSharedSkillProfile } from '../src/services/sharedSkillProfile.ts'

function skill(code, { eligible = 0, streak = 0, attained = false, direct = 1, curricula = 1 } = {}) {
  return {
    skillId: code, skillCode: code, skillName: code, curriculumCount: curricula,
    directCurriculumCount: direct, curricula: [],
    state: {
      eligible_opportunity_count: eligible, current_correct_streak: streak,
      criterion_attained_at: attained ? '2026-12-29T00:00:00Z' : null,
    },
  }
}

test('prioritizes direct unfinished goals using recorded opportunities', () => {
  const profile = { skills: [
    skill('MATH-001', { eligible: 4, streak: 0, direct: 0 }),
    skill('MATH-002', { eligible: 1, streak: 1 }),
    skill('MATH-003', { eligible: 5, streak: 0 }),
    skill('MATH-004'),
    skill('MATH-005', { attained: true }),
    skill('MATH-006', { curricula: 0, direct: 0 }),
  ] }
  const items = parentRecommendations(profile)
  assert.deepEqual(items.map(item => item.skill.skillCode), ['MATH-003', 'MATH-002', 'MATH-004', 'MATH-001'])
  assert.deepEqual(items.map(item => item.action), ['Review together', 'Encourage continued practice', 'Establish a starting point', 'Review together'])
  assert.equal(items.at(-1).alignment, 'related')
})

test('shared skill is recommended only once across two active curricula', () => {
  const learnerId = 'child'
  const states = [{
    learner_id: learnerId, skill_id: 'skill-1', skill_code: 'MATH-001',
    eligible_opportunity_count: 2, current_correct_streak: 1, criterion_attained_at: null,
  }]
  const projections = ['curriculum-a', 'curriculum-b'].map(id => ({
    scope: { associationId: id, contextId: 'context', contextName: 'School', curriculumId: id, revision: 1, title: id },
    progress: {
      learner_id: learnerId, context_id: 'context', curriculum_association_id: id,
      curriculum_id: id, curriculum_revision: 1, objectives: [{
        objective_id: 'objective', direct_skill_progress: [{ skill_id: 'skill-1', skill_code: 'MATH-001' }],
        partial_skill_progress: [],
      }],
    },
  }))
  const profile = buildSharedSkillProfile(learnerId, states, [], projections)
  assert.equal(profile.skills.length, 1)
  assert.equal(profile.sharedSkills, 1)
  assert.equal(parentRecommendations(profile).length, 1)
  assert.equal(parentRecommendations(profile)[0].skill.state.eligible_opportunity_count, 2)
})

test('profile refuses evidence from another child', () => {
  assert.throws(() => buildSharedSkillProfile('child-a', [{ learner_id: 'child-b', skill_id: 's', skill_code: 'MATH-001' }], [], []), /scope mismatch/)
})
