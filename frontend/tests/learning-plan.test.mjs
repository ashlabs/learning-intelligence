import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildPlanCandidates, buildLearningPlan, planForCandidate, practiceWindowFor, practiceWindowProgress,
} from '../src/services/learningPlan.ts'

function state(eligible = 4, attained = false, revision = 7) {
  return {
    revision, eligible_opportunity_count: eligible,
    total_evidence_count: eligible + 2,
    criterion_attained_at: attained ? '2026-12-29T00:00:00Z' : null,
    current_correct_streak: 1,
  }
}
function candidate(id = 'skill-a', skillCode = 'MATH-001', evidence = state(), alignment = 'Direct', milestone = null, order = 0) {
  return {
    target: { skillId: id, skillCode, objectiveId: 'obj-' + id, objectiveTitle: 'Objective ' + id, alignment },
    unitTitle: 'Unit', topicTitle: 'Topic', milestone, order, state: evidence,
  }
}
function prediction(p3, p5, revision = 7, skillCode = 'MATH-001') {
  return {
    skill_code: skillCode, state_revision: revision, status: 'available',
    model_version: 'learning-pace-1.0.0', reason: null,
    probabilities: { within_3: p3, within_5: p5 },
  }
}

test('current high pace uses a three-opportunity review window', () => {
  const item = planForCandidate(candidate(), prediction(0.75, 0.90))
  assert.equal(item.action, 'practice_3')
  assert.equal(item.opportunities, 3)
  assert.equal(item.predictionStatus, 'Prediction-informed')
  assert.deepEqual(item.probabilities, { within_3: 0.75, within_5: 0.90 })
})

test('intermediate pace uses a five-opportunity review window', () => {
  const item = planForCandidate(candidate(), prediction(0.55, 0.50 + 0.2))
  assert.equal(item.action, 'practice_5')
  assert.equal(item.opportunities, 5)
  assert.equal(item.predictionStatus, 'Prediction-informed')
})

test('low five-opportunity probability recommends support before practice', () => {
  const item = planForCandidate(candidate(), prediction(0.25, 0.49))
  assert.equal(item.action, 'support_first')
  assert.equal(item.opportunities, 3)
  assert.match(item.rationale, /supporting material|tutor/)
})

test('stale, inconsistent, wrong-skill and invalid probabilities are not used', () => {
  for (const estimate of [
    prediction(0.8, 0.9, 6),
    prediction(0.8, 0.7),
    prediction(-0.1, 0.7),
    prediction(0.8, 1.5),
    prediction(0.8, 0.9, 7, 'MATH-002'),
    prediction(Number.NaN, 0.9),
  ]) {
    const item = planForCandidate(candidate(), estimate)
    assert.equal(item.action, 'practice_review')
    assert.equal(item.probabilities, null)
    assert.equal(item.predictionStatus, 'Evidence-based')
  }
})

test('cold start and insufficient eligible evidence use explicit evidence-based windows', () => {
  const cold = planForCandidate(candidate('a', 'MATH-001', null))
  assert.equal(cold.action, 'gather_evidence')
  assert.equal(cold.opportunities, 3)
  assert.equal(cold.probabilities, null)
  const partial = planForCandidate(candidate('a', 'MATH-001', state(2)))
  assert.equal(partial.opportunities, 1)
  assert.equal(partial.predictionStatus, 'Evidence-based')
})

test('unsupported or failed model requests produce descriptive recommendations', () => {
  for (const estimate of [
    { ...prediction(0.4, 0.6), status: 'not_applicable', probabilities: null, reason: 'unsupported_skill' },
    { ...prediction(0.4, 0.6), status: 'unavailable', probabilities: null, reason: 'inference_unavailable' },
    null,
  ]) {
    const item = planForCandidate(candidate(), estimate)
    assert.equal(item.action, 'practice_review')
    assert.equal(item.predictionStatus, 'Evidence-based')
    assert.equal(item.probabilities, null)
  }
})

function mapping(id, code, evidence) {
  return { skill_id: id, skill_code: code, state: evidence }
}
function objective(id, direct = [], partial = []) {
  return { objective_id: id, direct_skill_progress: direct, partial_skill_progress: partial }
}
function unit(id, objectives) {
  return { unit_id: id, title: id, topics: [{ title: 'Topic', objectives: objectives.map(({ objective_id }) => ({ objective_id, title: objective_id })) }] }
}
function curriculum(...groups) {
  return {
    published: { curriculum: { curriculum_id: 'c1', draft_revision: 2 }, structure: { units: groups.map(([id, objs]) => unit(id, objs)) } },
    progress: { curriculum_id: 'c1', curriculum_revision: 2, objectives: groups.flatMap(([, objs]) => objs) },
  }
}

test('selects one pending target per skill, prefers direct mapping then earliest milestone', () => {
  const shared = mapping('a', 'MATH-001', state())
  const attained = mapping('b', 'MATH-002', state(5, true))
  const related = mapping('c', 'MATH-003', null)
  const { published, progress } = curriculum(
    ['first', [objective('part', [], [shared]), objective('attained', [attained])]],
    ['later', [objective('direct-late', [shared])]],
    ['earlier', [objective('direct-early', [shared]), objective('related', [], [related])]],
  )
  const result = buildPlanCandidates(published, progress, [
    { unit_id: 'first', target_date: '2027-01-01' },
    { unit_id: 'later', target_date: '2027-01-20' },
    { unit_id: 'earlier', target_date: '2027-01-10' },
  ])
  assert.equal(result.supportedSkillCount, 3)
  assert.equal(result.attainedSkillCount, 1)
  assert.equal(result.pending.length, 2)
  assert.equal(result.pending.find((c) => c.target.skillId === 'a').target.objectiveId, 'direct-early')
  assert.equal(result.pending.find((c) => c.target.skillId === 'c').target.alignment, 'Partial')
})

test('direct alignment, milestone and support need determine priority', () => {
  const support = candidate('support', 'MATH-001', state(), 'Direct', '2027-02-01', 1)
  const earlier = candidate('earlier', 'MATH-002', state(), 'Direct', '2027-01-01', 2)
  const ready = candidate('ready', 'MATH-003', state(), 'Direct', '2027-02-01', 0)
  const partial = candidate('partial', 'MATH-004', state(), 'Partial', '2026-12-01', 3)
  const plan = buildLearningPlan([ready, partial, support, earlier], new Map([
    ['MATH-001', prediction(0.1, 0.2, 7, 'MATH-001')],
    ['MATH-002', prediction(0.5, 0.6, 7, 'MATH-002')],
    ['MATH-003', prediction(0.8, 0.9, 7, 'MATH-003')],
    ['MATH-004', prediction(0.1, 0.2, 7, 'MATH-004')],
  ]))
  assert.deepEqual(plan.map((x) => x.target.skillId), ['earlier', 'support', 'ready', 'partial'])
})

test('unmapped objectives do not create plan items; attained goals remain excluded', () => {
  const { published, progress } = curriculum(['u', [objective('no-mapping')]])
  assert.deepEqual(buildPlanCandidates(published, progress, []), {
    pending: [], supportedSkillCount: 0, attainedSkillCount: 0,
  })
  const complete = curriculum(['u', [objective('done', [mapping('a', 'MATH-001', state(5, true))])]])
  assert.equal(buildPlanCandidates(complete.published, complete.progress, []).pending.length, 0)
  assert.throws(() => buildPlanCandidates(published, { ...progress, curriculum_revision: 3 }, []), /revision mismatch/)
})

test('practice window progresses only by new eligible opportunities, not total attempts', () => {
  const window = practiceWindowFor(planForCandidate(candidate(), prediction(0.8, 0.9)))
  assert.equal(window.baselineEligibleOpportunities, 4)
  const repeated = { ...state(4), total_evidence_count: 15 }
  assert.deepEqual(practiceWindowProgress(window, repeated), { completed: 0, attained: false, reviewReady: false })
  assert.deepEqual(practiceWindowProgress(window, state(5)), { completed: 1, attained: false, reviewReady: false })
  assert.deepEqual(practiceWindowProgress(window, state(7)), { completed: 3, attained: false, reviewReady: true })
})

test('observed attainment permits review early; inconsistent evidence does not fake progress', () => {
  const window = practiceWindowFor(planForCandidate(candidate(), prediction(0.55, 0.7)))
  assert.deepEqual(practiceWindowProgress(window, state(5, true)), { completed: 1, attained: true, reviewReady: true })
  assert.throws(() => practiceWindowProgress(window, state(2)), /evidence changed/i)
})
