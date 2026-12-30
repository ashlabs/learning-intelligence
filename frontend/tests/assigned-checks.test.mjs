import test from 'node:test'
import assert from 'node:assert/strict'
import { assignedCheckPlan } from '../src/services/assignedChecks.ts'

const check = {
  curriculum_revision: 2, current_revision: true, closed_at: null,
  targets: [
    { objective_id: 'a', objective_title: 'A', skill_id: '1', skill_code: 'MATH-001', alignment: 'direct', outcome: 'correct' },
    { objective_id: 'b', objective_title: 'B', skill_id: '2', skill_code: 'MATH-002', alignment: 'direct', outcome: 'incorrect' },
    { objective_id: 'c', objective_title: 'C', skill_id: '3', skill_code: 'MATH-003', alignment: 'partial', outcome: 'unassessed' },
  ],
}

test('continuation retains only unassessed targets and original alignment', () => {
  assert.deepEqual(assignedCheckPlan(check, 2), {
    targets: [{ objectiveId: 'c', objectiveTitle: 'C', skillId: '3', skillCode: 'MATH-003', alignment: 'Partial' }],
    unsupportedObjectives: 0,
  })
})

test('closed or superseded checks cannot start', () => {
  assert.equal(assignedCheckPlan({ ...check, closed_at: '2026-12-29' }, 2).targets.length, 0)
  assert.equal(assignedCheckPlan({ ...check, current_revision: false }, 2).targets.length, 0)
  assert.equal(assignedCheckPlan(check, 3).targets.length, 0)
})
