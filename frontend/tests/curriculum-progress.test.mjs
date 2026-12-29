import test from 'node:test'
import assert from 'node:assert/strict'
import { objectiveGoalProgress, summarizeObjectiveGoals } from '../src/services/progressSummary.ts'

function skill(id, total = 0, attained = false) {
  return {
    mapping_id: `mapping-${id}`,
    skill_id: id,
    skill_code: id,
    state: total || attained ? {
      total_evidence_count: total,
      criterion_attained_at: attained ? '2026-12-29T00:00:00Z' : null,
      current_correct_streak: 0,
    } : null,
  }
}

function objective(id, direct = [], partial = []) {
  return {
    objective_id: id,
    direct_skill_progress: direct,
    partial_skill_progress: partial,
    resolution_status: direct.length || partial.length ? 'mapped' : 'unsupported',
    coverage_status: direct.length ? (partial.length ? 'mixed' : 'direct')
      : partial.length ? 'partial' : 'unavailable',
  }
}

test('direct objectives require every directly mapped goal to be attained', () => {
  assert.deepEqual(objectiveGoalProgress(objective('o', [skill('a', 5, true), skill('b', 2)])), {
    status: 'in_progress', directGoals: 2, reachedDirectGoals: 1,
  })
  assert.deepEqual(objectiveGoalProgress(objective('o', [skill('a', 5, true), skill('b', 7, true)])), {
    status: 'reached', directGoals: 2, reachedDirectGoals: 2,
  })
})

test('historical attainment is preserved even when the current streak is zero', () => {
  assert.equal(objectiveGoalProgress(objective('o', [skill('a', 9, true)])).status, 'reached')
})

test('related skill attainment never credits directly mapped objective progress', () => {
  assert.deepEqual(objectiveGoalProgress(objective('o', [], [skill('a', 7, true)])), {
    status: 'related_only', directGoals: 0, reachedDirectGoals: 0,
  })
  assert.equal(
    objectiveGoalProgress(objective('o', [skill('b')], [skill('a', 7, true)])).status,
    'not_started',
  )
})

test('missing progress is not treated as an unmapped or not-started objective', () => {
  assert.equal(objectiveGoalProgress(undefined).status, 'unavailable')
  assert.equal(objectiveGoalProgress(objective('o')).status, 'unmapped')
  assert.equal(objectiveGoalProgress(objective('o', [skill('a')])).status, 'not_started')
})

test('duplicate skill mappings count one direct practice goal', () => {
  assert.deepEqual(objectiveGoalProgress(objective('o', [skill('a', 4, true), skill('a', 4, true)])), {
    status: 'reached', directGoals: 1, reachedDirectGoals: 1,
  })
})

test('summary counts every published objective once and all six categories reconcile', () => {
  const objectives = [
    objective('reached', [skill('a', 4, true)]),
    objective('started', [skill('b', 1)]),
    objective('not-started', [skill('c')]),
    objective('related', [], [skill('a', 4, true)]),
    objective('unmapped'),
  ]
  const byId = new Map(objectives.map((o) => [o.objective_id, o]))
  const ids = ['reached', 'started', 'not-started', 'related', 'unmapped', 'missing', 'reached']

  assert.deepEqual(summarizeObjectiveGoals(ids, byId), {
    total: 6,
    directObjectives: 3,
    counts: {
      reached: 1, in_progress: 1, not_started: 1,
      related_only: 1, unmapped: 1, unavailable: 1,
    },
  })
})

test('unit and topic summaries use only their own published objective IDs', () => {
  const byId = new Map([
    ['one', objective('one', [skill('a', 4, true)])],
    ['two', objective('two', [skill('b', 1)])],
    ['three', objective('three', [], [skill('a', 4, true)])],
  ])
  const topic = summarizeObjectiveGoals(['one'], byId)
  assert.equal(topic.total, 1)
  assert.equal(topic.directObjectives, 1)
  assert.equal(topic.counts.reached, 1)

  const unit = summarizeObjectiveGoals(['two', 'three'], byId)
  assert.equal(unit.total, 2)
  assert.equal(unit.directObjectives, 1)
  assert.equal(unit.counts.reached, 0)
  assert.equal(unit.counts.in_progress, 1)
  assert.equal(unit.counts.related_only, 1)
})

test('same canonical skill can support different objectives without declaring mastery', () => {
  const shared = skill('a', 4, true)
  const byId = new Map([
    ['direct1', objective('direct1', [shared])],
    ['direct2', objective('direct2', [shared])],
    ['partial', objective('partial', [], [shared])],
  ])
  const summary = summarizeObjectiveGoals(['direct1', 'direct2', 'partial'], byId)
  assert.equal(summary.total, 3)
  assert.equal(summary.directObjectives, 2)
  assert.equal(summary.counts.reached, 2)
  assert.equal(summary.counts.related_only, 1)
})

test('empty sections and curricula handle zero objectives', () => {
  const summary = summarizeObjectiveGoals([], new Map())
  assert.equal(summary.total, 0)
  assert.equal(summary.directObjectives, 0)
  assert.equal(Object.values(summary.counts).reduce((a, b) => a + b, 0), 0)
})
