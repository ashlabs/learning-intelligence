import test from 'node:test'
import assert from 'node:assert/strict'
import {
  objectiveIdsForSelection, navigationMetric, buildCurriculumNavigation,
  classNavigationRows, targetLabel, findNavigationNode,
} from '../src/services/curriculumNavigation.ts'

const published = {
  curriculum: { curriculum_id: 'c', title: 'Math', draft_revision: 4 },
  structure: { units: [
    { unit_id: 'u1', title: 'Numbers', topics: [
      { topic_id: 't1', title: 'Integers', objectives: [
        { objective_id: 'o1', title: 'Addition' }, { objective_id: 'o2', title: 'Subtraction' },
      ] },
      { topic_id: 't2', title: 'Other', objectives: [{ objective_id: 'o3', title: 'Related skill' }] },
    ] },
    { unit_id: 'u2', title: 'Algebra', topics: [
      { topic_id: 't3', title: 'Equations', objectives: [
        { objective_id: 'o4', title: 'Unsupported' }, { objective_id: 'o5', title: 'Missing' },
      ] },
    ] },
  ] },
}
const assignment = {
  curriculum_id: 'c', learning_context_id: 'ctx', curriculum_association_id: 'a',
  status: 'active', end_date: '2027-03-01',
  unit_milestones: [{ unit_id: 'u1', target_date: '2027-01-15' }],
}
const goalReached = { criterion_attained_at: '2026-12-29', current_correct_streak: 3, total_evidence_count: 3 }
const goalStarted = { criterion_attained_at: null, current_correct_streak: 2, total_evidence_count: 2 }
const projection = {
  learner_id: 'l', context_id: 'ctx', curriculum_association_id: 'a',
  curriculum_id: 'c', curriculum_revision: 4,
  objectives: [
    { objective_id: 'o1', direct_skill_progress: [{ skill_id: 's1', state: goalReached }], partial_skill_progress: [] },
    { objective_id: 'o2', direct_skill_progress: [{ skill_id: 's1', state: goalStarted }], partial_skill_progress: [] },
    { objective_id: 'o3', direct_skill_progress: [], partial_skill_progress: [{ skill_id: 's2', state: goalReached }] },
    { objective_id: 'o4', direct_skill_progress: [], partial_skill_progress: [] },
  ],
}
const record = { learner: { learner_id: 'l' }, unavailable: false,
  assignments: [{ association: assignment, published, progress: projection }] }

test('navigation selects only objectives in the requested curriculum, unit, topic or objective', () => {
  assert.deepEqual(objectiveIdsForSelection(published), ['o1','o2','o3','o4','o5'])
  assert.deepEqual(objectiveIdsForSelection(published, { kind: 'unit', id: 'u1' }), ['o1','o2','o3'])
  assert.deepEqual(objectiveIdsForSelection(published, { kind: 'topic', id: 't1' }), ['o1','o2'])
  assert.deepEqual(objectiveIdsForSelection(published, { kind: 'objective', id: 'o3' }), ['o3'])
  assert.deepEqual(objectiveIdsForSelection(published, { kind: 'curriculum', id: 'other' }), [])
  assert.deepEqual(objectiveIdsForSelection(published, { kind: 'unit', id: 'missing' }), [])
})

test('direct objective goals exclude related, unsupported and missing data', () => {
  const ids = objectiveIdsForSelection(published)
  assert.deepEqual(navigationMetric(ids, [projection]), {
    reached: 1, total: 2, unavailable: 1, related: 1, unsupported: 1,
  })
  assert.deepEqual(navigationMetric(ids, [projection, null]), {
    reached: 1, total: 2, unavailable: 6, related: 1, unsupported: 1,
  })
  assert.equal(navigationMetric(ids, [null]).total, 0)
  assert.equal(navigationMetric(['o2'], [{ ...projection, objectives: [
    { objective_id: 'o2', direct_skill_progress: [{ skill_id: 's1', state: null }], partial_skill_progress: [] },
  ] }]).total, 1)
})

test('tree builds real hierarchy, deadline and scoped goal totals', () => {
  const tree = buildCurriculumNavigation(published, [projection], [assignment])
  assert.equal(tree.target, 'Target: 2027-03-01')
  assert.equal(tree.children[0].target, 'Target: 2027-01-15')
  assert.equal(tree.children[1].target, undefined)
  const topic = findNavigationNode(tree, { kind: 'topic', id: 't1' })
  assert.deepEqual(topic.metric, { reached: 1, total: 2, unavailable: 0, related: 0, unsupported: 0 })
  const objective = findNavigationNode(tree, { kind: 'objective', id: 'o2' })
  assert.equal(objective.detail, 'Practice goal: 2/3')
  assert.equal(findNavigationNode(tree, { kind: 'unit', id: 'not-present' }), undefined)
})

test('teacher milestone varies if dates differ or are absent for some learners', () => {
  assert.equal(targetLabel(['2027-01-15','2027-01-15']), 'Target: 2027-01-15')
  assert.equal(targetLabel(['2027-01-15','2027-01-16']), 'Targets vary')
  assert.equal(targetLabel(['2027-01-15', undefined]), 'Targets vary')
  assert.equal(targetLabel([null, undefined]), undefined)
  const tree = buildCurriculumNavigation(published, [projection, projection], [assignment, { ...assignment, unit_milestones: [] }], true)
  assert.equal(tree.metric.total, 4)
  assert.equal(tree.metric.reached, 2)
  assert.equal(tree.children[0].target, 'Targets vary')
})

test('teacher class navigation ignores other revisions, inactive or ambiguous associations', () => {
  const row = (records) => classNavigationRows(records, published)[0]
  assert.equal(row([record]).status, 'ready')
  assert.equal(row([{ ...record, unavailable: true }]).status, 'unavailable')
  assert.equal(row([{ ...record, assignments: [...record.assignments, ...record.assignments] }]).status, 'unavailable')
  assert.equal(row([{ ...record, assignments: [{ ...record.assignments[0], published: { ...published,
    curriculum: { ...published.curriculum, draft_revision: 5 } } }] }]).status, 'different_revision')
  assert.equal(row([{ ...record, assignments: [{ ...record.assignments[0], association: { ...assignment, status: 'inactive' } }] }]).status, 'not_assigned')
  for (const mismatch of [{ learner_id: 'other' }, { context_id: 'other' }, { curriculum_association_id: 'other' },
    { curriculum_id: 'other' }, { curriculum_revision: 3 }]) {
    assert.equal(row([{ ...record, assignments: [{ ...record.assignments[0], progress: { ...projection, ...mismatch } }] }]).progress, null)
  }
})
