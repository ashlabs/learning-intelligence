import test from 'node:test'
import assert from 'node:assert/strict'
import { buildSharedSkillProfile, verifyCurriculumProgressScope } from '../src/services/sharedSkillProfile.ts'

const learner = 'learner-a'
const catalogue = [
  { skill_id: 'skill-1', skill_code: 'MATH-001', name: 'Fraction conversions' },
  { skill_id: 'skill-2', skill_code: 'MATH-002', name: 'Equations' },
]
const mapping = (id = 'skill-1', code = 'MATH-001') => ({
  skill_id: id, skill_code: code, mapping_id: 'map-' + id,
  state: {
    // Must not be summed with or substituted for the authoritative state.
    total_evidence_count: 500,
    criterion_attained_at: '2026-12-01T00:00:00Z',
  },
})
const state = (id = 'skill-1', code = 'MATH-001', attained = true) => ({
  learner_id: learner,
  skill_id: id,
  skill_code: code,
  total_evidence_count: 5,
  eligible_opportunity_count: 4,
  current_correct_streak: 0,
  criterion_attained_at: attained ? '2026-12-01T00:00:00Z' : null,
})
const objective = (id, direct = [], partial = []) => ({
  objective_id: id, direct_skill_progress: direct, partial_skill_progress: partial,
})
function projection(curriculumId, associationId, objectives, revision = 1, contextId = 'context-1') {
  const scope = {
    curriculumId, associationId, revision, contextId,
    title: 'Curriculum ' + curriculumId, contextName: 'Context ' + contextId,
  }
  return {
    scope,
    progress: {
      learner_id: learner,
      curriculum_id: curriculumId,
      curriculum_revision: revision,
      curriculum_association_id: associationId,
      context_id: contextId,
      objectives,
    },
  }
}

test('one attained canonical record is shared across two directly aligned curricula', () => {
  const profile = buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()])]),
    projection('b', 'b1', [objective('y', [mapping()])]),
  ])
  assert.equal(profile.skills.length, 1)
  assert.equal(profile.goalsReached, 1)
  assert.equal(profile.sharedSkills, 1)
  assert.equal(profile.sharedDirectGoalsReached, 1)
  const skill = profile.skills[0]
  assert.equal(skill.skillName, 'Fraction conversions')
  assert.equal(skill.state.total_evidence_count, 5)
  assert.equal(skill.state.eligible_opportunity_count, 4)
  assert.equal(skill.directCurriculumCount, 2)
  assert.equal(skill.curricula.length, 2)
})

test('related alignment is displayed but not counted as a shared direct goal', () => {
  const profile = buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()])]),
    projection('b', 'b1', [objective('y', [], [mapping()])]),
  ])
  assert.equal(profile.sharedSkills, 1)
  assert.equal(profile.sharedDirectGoalsReached, 0)
  assert.equal(profile.skills[0].directCurriculumCount, 1)
  assert.equal(profile.skills[0].curricula[1].relatedObjectives, 1)
})

test('multiple associations for the same curriculum revision do not inflate coverage', () => {
  const profile = buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()])]),
    projection('a', 'a2', [objective('x', [mapping()])], 1, 'context-2'),
  ])
  assert.equal(profile.sharedSkills, 0)
  assert.equal(profile.sharedDirectGoalsReached, 0)
  assert.equal(profile.skills[0].curricula.length, 1)
  assert.equal(profile.skills[0].curricula[0].directObjectives, 1)
  assert.equal(profile.skills[0].curricula[0].contexts.length, 2)
})

test('separate revisions remain attributable but do not count as separate curricula', () => {
  const profile = buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()])], 1),
    projection('a', 'a2', [objective('x', [mapping()])], 2),
  ])
  assert.equal(profile.skills[0].curricula.length, 2)
  assert.equal(profile.skills[0].curriculumCount, 1)
  assert.equal(profile.sharedSkills, 0)
})

test('historical skill records remain visible without an active curriculum mapping', () => {
  const profile = buildSharedSkillProfile(learner, [state('old-id', 'OLD-001')], catalogue, [])
  assert.equal(profile.goalsReached, 1)
  assert.equal(profile.skills[0].skillName, 'OLD-001')
  assert.equal(profile.skills[0].curricula.length, 0)
})

test('mapped skills with no learner state remain not started despite repeated projection state', () => {
  const profile = buildSharedSkillProfile(learner, [], catalogue, [
    projection('a', 'a1', [objective('x', [mapping('skill-2', 'MATH-002')])]),
  ])
  assert.equal(profile.goalsReached, 0)
  assert.equal(profile.skills[0].state, null)
  assert.equal(profile.skills[0].skillName, 'Equations')
  assert.equal(profile.skills.length, 1)
})

test('mixed curriculum mapping reports both direct and related objective counts', () => {
  const profile = buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()]), objective('y', [], [mapping()])]),
  ])
  assert.equal(profile.skills[0].curricula[0].directObjectives, 1)
  assert.equal(profile.skills[0].curricula[0].relatedObjectives, 1)
})

test('state without attainment cannot count as a transferred goal', () => {
  const profile = buildSharedSkillProfile(learner, [state('skill-1', 'MATH-001', false)], catalogue, [
    projection('a', 'a1', [objective('x', [mapping()])]),
    projection('b', 'b1', [objective('y', [mapping()])]),
  ])
  assert.equal(profile.sharedSkills, 1)
  assert.equal(profile.sharedDirectGoalsReached, 0)
  assert.equal(profile.goalsReached, 0)
})

test('scope checks reject another learner, context, association, curriculum or revision', () => {
  const { scope, progress } = projection('a', 'a1', [])
  verifyCurriculumProgressScope(learner, scope, progress)
  for (const bad of [
    { learner_id: 'another' }, { context_id: 'another' },
    { curriculum_association_id: 'another' }, { curriculum_id: 'another' },
    { curriculum_revision: 2 },
  ]) {
    assert.throws(() => verifyCurriculumProgressScope(learner, scope, { ...progress, ...bad }), /scope mismatch/)
  }
  assert.throws(() => buildSharedSkillProfile(learner, [{ ...state(), learner_id: 'other' }], catalogue, []), /scope mismatch/)
})

test('conflicting or duplicated canonical state cannot inflate proficiency counts', () => {
  assert.throws(() => buildSharedSkillProfile(learner, [state(), state()], catalogue, []), /Duplicate canonical skill state/)
  assert.throws(() => buildSharedSkillProfile(learner, [state()], catalogue, [
    projection('a', 'a1', [objective('x', [mapping('another-id', 'MATH-001')])]),
  ]), /Inconsistent canonical skill identity/)
})
