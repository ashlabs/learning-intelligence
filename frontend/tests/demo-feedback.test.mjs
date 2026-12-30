import test from 'node:test'
import assert from 'node:assert/strict'
import { buildDemoFeedback } from '../src/services/demoFeedback.ts'
import { compareClosedChecks, comparableCheckPairs } from '../src/services/checkComparison.ts'

function target(skill, alignment, outcome, pending = false, objective = skill) {
  return {
    skill_id: skill, skill_code: skill, objective_id: objective,
    alignment, outcome, evidence_pending: pending,
  }
}
function check(id, start, closed, targets, revision = 3) {
  return { check_id: id, assigned_at: start, closed_at: closed, curriculum_revision: revision, targets }
}
const baseline = check('baseline', '2026-12-27T10:00:00Z', '2026-12-27T11:00:00Z', [
  target('1', 'direct', 'incorrect'),
  target('2', 'direct', 'correct'),
  target('3', 'partial', 'incorrect'),
  target('4', 'direct', 'unassessed'),
  target('5', 'direct', 'correct', true),
  target('6', 'direct', 'correct'),
])
const followup = check('followup', '2026-12-29T10:00:00Z', '2026-12-29T11:00:00Z', [
  target('1', 'direct', 'correct'),
  target('2', 'direct', 'incorrect'),
  target('3', 'partial', 'correct'),
  target('4', 'direct', 'correct'),
  target('5', 'direct', 'correct'),
  target('6', 'direct', 'incorrect', false, 'other-objective'),
])

test('compares paired checked targets only, keeping direct and related separate', () => {
  assert.deepEqual(compareClosedChecks(baseline, followup), {
    direct: { count: 2, baselineCorrect: 1, followupCorrect: 1, improved: 1, declined: 1 },
    related: { count: 1, baselineCorrect: 0, followupCorrect: 1, improved: 1, declined: 0 },
    matched: 3, baselineTargets: 6, followupTargets: 6,
  })
})

test('rejects different revisions, open checks, overlap, and changed alignment', () => {
  assert.equal(compareClosedChecks(baseline, { ...followup, curriculum_revision: 4 }), null)
  assert.equal(compareClosedChecks(baseline, { ...followup, closed_at: null }), null)
  assert.equal(compareClosedChecks(baseline, { ...followup, assigned_at: '2026-12-27T10:30:00Z' }), null)
  assert.equal(compareClosedChecks(baseline, { ...followup, targets: [target('1', 'partial', 'correct')] }).matched, 0)
  assert.equal(compareClosedChecks(baseline, baseline), null)
})

test('duplicate target records fail closed', () => {
  assert.equal(compareClosedChecks(baseline, { ...followup, targets: [followup.targets[0], followup.targets[0]] }), null)
})

test('generates pairs only within the same closed revision', () => {
  const pairs = comparableCheckPairs([followup, baseline, { ...followup, check_id: 'other-rev', curriculum_revision: 4 }])
  assert.equal(pairs.length, 1)
  assert.equal(pairs[0].baseline.check_id, 'baseline')
  assert.equal(pairs[0].followup.check_id, 'followup')
})

test('feedback export contains only structured, non-identifying fields', () => {
  assert.deepEqual(buildDemoFeedback('teacher', 4, 5, 'response_time'), {
    schema_version: 1, perspective: 'teacher', ease_of_use: 4, perceived_usefulness: 5, issue: 'response_time',
  })
  for (const args of [
    ['teacher', 0, 5, 'none'],
    ['student', 3, 6, 'none'],
    ['parent', 3.5, 4, 'none'],
    ['other', 3, 3, 'none'],
    ['administrator', 4, 4, 'free text'],
  ]) assert.throws(() => buildDemoFeedback(...args))
})
