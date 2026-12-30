import test from 'node:test'
import assert from 'node:assert/strict'
import { verifiedHomeProjection, homeRecommendation, directSkillSummary, actionableHomeCheck,
  latestHomeHistory, resolveHomeTarget } from '../src/services/learnerHome.ts'

function fixture(id, alignment = 'Direct', milestone = null) {
  const context = { context_id: 'ctx', learner_id: 'l', status: 'active' }
  const association = { curriculum_association_id: id, curriculum_id: id, learning_context_id: 'ctx',
    status: 'active', unit_milestones: milestone ? [{ unit_id: 'u', target_date: milestone }] : [] }
  const published = { curriculum: { curriculum_id: id, title: 'Math', draft_revision: 4 },
    structure: { units: [{ unit_id: 'u', title: 'Unit', topics: [{ topic_id: 't', title: 'Topic',
      objectives: [{ objective_id: 'o', title: 'Current objective' }] }] }] } }
  const mapping = { skill_id: 's', skill_code: 'MATH-001', state: null }
  const progress = { learner_id: 'l', context_id: 'ctx', curriculum_association_id: id,
    curriculum_id: id, curriculum_revision: 4, objectives: [{ objective_id: 'o',
      direct_skill_progress: alignment === 'Direct' ? [mapping] : [],
      partial_skill_progress: alignment === 'Partial' ? [mapping] : [] }] }
  return { context, association, published, progress }
}
test('home projection must match learner, context, association, curriculum and revision', () => {
  const c = fixture('a')
  assert.equal(verifiedHomeProjection('l', c, c.progress), c.progress)
  for (const mismatch of [{ learner_id: 'x' }, { context_id: 'x' }, { curriculum_association_id: 'x' },
    { curriculum_id: 'x' }, { curriculum_revision: 3 }]) {
    assert.equal(verifiedHomeProjection('l', c, { ...c.progress, ...mismatch }), null)
  }
  assert.equal(verifiedHomeProjection('l', { ...c, context: { ...c.context, learner_id: 'x' } }, c.progress), null)
  assert.equal(verifiedHomeProjection('l', { ...c, association: { ...c.association, status: 'archived' } }, c.progress), null)
  assert.equal(verifiedHomeProjection('l', c, undefined), null)
})
test('recommendation prioritizes direct practice and then educator milestone', () => {
  const a = fixture('a', 'Partial', '2027-01-01')
  const b = fixture('b', 'Direct', '2027-03-01')
  const c = fixture('c', 'Direct', '2027-02-01')
  const result = homeRecommendation('l', [a,b,c], {a:a.progress,b:b.progress,c:c.progress}, null, '2026-12-29')
  assert.equal(result.curriculum, c)
  assert.equal(result.item.target.alignment, 'Direct')
  assert.equal(result.item.probabilities, null)
})
test('no recommendation from future, missing, stale or attained skill data', () => {
  const c = fixture('a')
  const recommend = (curriculum, projection, profile = null) =>
    homeRecommendation('l', [curriculum], { a: projection }, profile, '2026-12-29')
  assert.equal(recommend({...c, association:{...c.association,start_date:'2027-01-01'}},c.progress), null)
  assert.equal(recommend(c, undefined), null)
  assert.equal(recommend(c, {...c.progress,curriculum_revision:3}), null)
  assert.equal(recommend(c, c.progress, {skills:[{skillId:'s',state:{criterion_attained_at:'2026-12-28'}}]}), null)
})
test('summary counts unique direct skills, not related or historical evidence', () => {
  const profile = { skills: [
    { skillId:'s1', directCurriculumCount:2, state:{criterion_attained_at:'2026-12-27',total_evidence_count:3} },
    { skillId:'s2', directCurriculumCount:1, state:{total_evidence_count:1} },
    { skillId:'s3', directCurriculumCount:1, state:null },
    { skillId:'s4', directCurriculumCount:0, state:{criterion_attained_at:'2026-12-27'} },
  ] }
  assert.deepEqual(directSkillSummary(profile), {total:3,reached:1,remaining:2,withEvidence:2})
  assert.equal(directSkillSummary(null), null)
})
test('launch uses current objective title and rejects stale or changed mapping', () => {
  const c = fixture('a')
  const target = { objectiveId:'o', objectiveTitle:'Old title', skillId:'s', skillCode:'MATH-001', alignment:'Direct' }
  assert.deepEqual(resolveHomeTarget(c.published,c.progress,target), {...target,objectiveTitle:'Current objective'})
  for (const mismatch of [{objectiveId:'x'},{skillId:'x'},{skillCode:'x'},{alignment:'Partial'}]) {
    assert.equal(resolveHomeTarget(c.published,c.progress,{...target,...mismatch}),null)
  }
  assert.equal(resolveHomeTarget(c.published,{...c.progress,curriculum_revision:3},target),null)
})
test('only open current checks with remaining targets can launch', () => {
  const check = {current_revision:true, curriculum_revision:4, closed_at:null, targets:[{outcome:'unassessed'}]}
  assert.equal(actionableHomeCheck(check,4),true)
  assert.equal(actionableHomeCheck(check,5),false)
  assert.equal(actionableHomeCheck({...check,current_revision:false},4),false)
  assert.equal(actionableHomeCheck({...check,closed_at:'2026-12-29'},4),false)
  assert.equal(actionableHomeCheck({...check,targets:[{outcome:'correct'}]},4),false)
})
test('latest activity ignores invalid timestamps and sorts across curricula', () => {
  const older = {entry:{submitted_at:'2026-12-27T12:00:00Z'}}
  const newer = {entry:{submitted_at:'2026-12-29T12:00:00Z'}}
  assert.equal(latestHomeHistory([older,newer,{entry:{submitted_at:'invalid'}}]),newer)
  assert.equal(latestHomeHistory([]),null)
})
