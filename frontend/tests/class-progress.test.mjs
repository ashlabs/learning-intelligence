import test from 'node:test'
import assert from 'node:assert/strict'
import { classCurriculumGroups, classProgressMatches, summarizeClassLearner } from '../src/services/classProgress.ts'

const published = {
  curriculum: { curriculum_id: 'c', title: 'Algebra', draft_revision: 4 },
  structure: { units: [
    { unit_id: 'u1', title: 'Equations', topics: [{ objectives: [{ objective_id: 'o1', title: 'Solve equations' }] }] },
    { unit_id: 'u2', title: 'Numbers', topics: [{ objectives: [{ objective_id: 'o2', title: 'Numbers' }] }] },
  ] },
}
const association = { curriculum_id: 'c', curriculum_association_id: 'a', learning_context_id: 'ctx', status: 'active' }
function state(eligible, streak, reached = false) {
  return { eligible_opportunity_count: eligible, current_correct_streak: streak, total_evidence_count: eligible,
    criterion_attained_at: reached ? '2026-12-28T00:00:00Z' : null }
}
function progress(s1, s2) {
  return { learner_id: 'l', context_id: 'ctx', curriculum_association_id: 'a',
    curriculum_id: 'c', curriculum_revision: 4, objectives: [
      { objective_id: 'o1', direct_skill_progress: [{ skill_id: 's1', state: s1 }], partial_skill_progress: [] },
      { objective_id: 'o2', direct_skill_progress: [], partial_skill_progress: [{ skill_id: 's2', state: s2 }] },
    ] }
}

test('direct goals exclude related-only alignment even if related goal attained', () => {
  const result = summarizeClassLearner(published, progress(null, state(3, 3, true)), association, '2026-12-29')
  assert.equal(result.summary.directObjectives, 1)
  assert.equal(result.summary.counts.reached, 0)
  assert.equal(result.summary.counts.related_only, 1)
  assert.equal(result.intervention.label, 'Establish a starting point')
})

test('due milestone prioritizes a check-in only where direct goals remain open', () => {
  const withMilestone = { ...association, unit_milestones: [{ unit_id: 'u1', target_date: '2026-12-29' }] }
  const result = summarizeClassLearner(published, progress(state(1, 1), null), withMilestone, '2026-12-29')
  assert.equal(result.intervention.label, 'Milestone check-in')
  assert.equal(result.intervention.priority, 'review')
  const reached = summarizeClassLearner(published, progress(state(3, 3, true), null), withMilestone, '2026-12-29')
  assert.equal(reached.intervention.label, 'Direct goals reached')
})

test('practice check-in uses eligible evidence rather than total attempts or partial attainment', () => {
  const result = summarizeClassLearner(published, progress(state(4, 0), null), association, '2026-12-29')
  assert.equal(result.intervention.label, 'Practice check-in')
  assert.match(result.intervention.detail, /Solve equations/)
  const recent = summarizeClassLearner(published, progress(state(2, 0), null), association, '2026-12-29')
  assert.equal(recent.intervention.label, 'Continue practice')
})

test('future assigned start date is not an intervention', () => {
  const result = summarizeClassLearner(published, progress(null, null), { ...association, start_date: '2027-01-05' }, '2026-12-29')
  assert.equal(result.intervention.label, 'Scheduled')
  assert.equal(result.intervention.priority, 'none')
})

test('class groups distinguish curriculum revisions and exclude inactive assignments', () => {
  const revised = { ...published, curriculum: { ...published.curriculum, draft_revision: 5 } }
  const records = [{ learner: { learner_id: 'l' }, assignments: [
    { association, published }, { association, published }, { association, published: revised },
    { association: { ...association, status: 'archived' }, published: { ...revised, curriculum: { ...revised.curriculum, draft_revision: 6 } } },
  ] }]
  assert.deepEqual(classCurriculumGroups(records).map(item => item.curriculum.draft_revision), [4, 5])
})

test('class progress response must match learner, class context, association and revision', () => {
  const value = progress(null, null)
  assert.equal(classProgressMatches(value, 'l', 'ctx', association, published), true)
  for (const changed of [{ learner_id: 'other' }, { context_id: 'personal' },
    { curriculum_association_id: 'other' }, { curriculum_id: 'other' }, { curriculum_revision: 3 }]) {
    assert.equal(classProgressMatches({ ...value, ...changed }, 'l', 'ctx', association, published), false)
  }
})
