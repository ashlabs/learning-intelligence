import test from 'node:test'
import assert from 'node:assert/strict'
import { authoringStep, curriculumWorkflow, issueStep, objectiveReviewComplete, uploadAndQueueExtraction } from '../src/services/curriculumWorkflow.ts'
import { parseWorkspacePath } from '../src/services/workspaceRoutes.ts'

const curriculumId = '00000000-0000-4000-8000-000000000001'
const schoolId = '00000000-0000-4000-8000-000000000002'
const revision = 5
const sourceId = 's-1'
const source = (status = 'pending') => ({ source_id: sourceId, extraction_status: status })
const job = (status) => ({ status, input_revision: revision })
const issue = (code, objective_ids = []) => ({ code, objective_ids, message: code })
const reviewed = (resolution = 'unsupported', mappings = []) => ({
  objective_id: 'o-1', resolution_status: resolution, resolution_rationale: 'Educator rationale',
  reviewed_at: '2026-12-29T00:00:00Z', mappings,
})
const mapping = (review_status = 'approved', skill_status = 'active', alignment_type = 'direct') => ({
  review_status, skill_status, alignment_type,
})
const structured = [{ unit_id: 'u-1', topics: [{ topic_id: 't-1', objectives: [{ objective_id: 'o-1' }] }] }]
function snapshot({ units = [], sources = [], relationships = [], objectives = [], ready = false, issues = [],
  status = 'draft', jobs = {}, readinessRevision = revision } = {}) {
  return {
    curriculum: { curriculum_id: curriculumId, draft_revision: revision, status },
    sources, structure: { draft_revision: revision, units },
    prerequisites: { draft_revision: revision, prerequisites: relationships },
    mappings: { draft_revision: revision, objectives },
    readiness: { draft_revision: readinessRevision, ready, issues },
    jobs: { structure: null, prerequisites: null, 'skill-mappings': null, ...jobs },
  }
}

test('new draft recommends source upload with manual authoring still available', () => {
  const flow = curriculumWorkflow(snapshot({ issues: [issue('INCOMPLETE_STRUCTURE')] }))
  assert.equal(flow.recommended, 'sources')
  assert.equal(flow.canSubmit, false)
  assert.equal(flow.objectiveCount, 0)
})
test('extraction in progress and completed extraction route to the relevant step', () => {
  assert.equal(curriculumWorkflow(snapshot({ sources: [{ source: source('processing'), job: job('running') }] })).recommended, 'sources')
  assert.equal(curriculumWorkflow(snapshot({ sources: [{ source: source('extracted'), job: job('succeeded') }] })).recommended, 'outline')
})
test('existing incomplete structure goes to structure editor rather than requiring another upload', () => {
  assert.equal(curriculumWorkflow(snapshot({ units: [{ topics: [] }], issues: [issue('INCOMPLETE_STRUCTURE')] })).recommended, 'outline')
})
test('complete structure recommends prerequisites and zero generated relationships are legitimate', () => {
  const draft = snapshot({ units: structured, issues: [issue('UNREVIEWED_OBJECTIVES', ['o-1'])] })
  assert.equal(curriculumWorkflow(draft).recommended, 'dependencies')
  draft.jobs.prerequisites = job('succeeded')
  assert.equal(curriculumWorkflow(draft).recommended, 'alignment')
  assert.equal(curriculumWorkflow(draft).steps.find(s => s.id === 'dependencies').description, 'None proposed')
})
test('invalid prerequisite graph maps to correction step', () => {
  const flow = curriculumWorkflow(snapshot({
    units: structured, objectives: [reviewed()], issues: [issue('INVALID_PREREQUISITE_GRAPH')],
  }))
  assert.equal(flow.recommended, 'dependencies')
  assert.equal(flow.canSubmit, false)
})
test('AI suggestions are not counted as reviewed and a valid unsupported resolution is', () => {
  const suggested = { ...reviewed(), reviewed_at: null, resolution_status: 'pending', ai_suggestion: { status: 'unsupported', rationale: 'AI' } }
  assert.equal(objectiveReviewComplete(suggested), false)
  assert.equal(curriculumWorkflow(snapshot({ units: structured, objectives: [suggested] })).reviewedCount, 0)
  assert.equal(objectiveReviewComplete(reviewed()), true)
  assert.equal(objectiveReviewComplete(reviewed('mapped', [mapping()])), true)
})
test('proposed or inactive alignments, missing rationale and inconsistent resolution remain incomplete', () => {
  for (const objective of [
    reviewed('mapped', [mapping('proposed')]), reviewed('mapped', [mapping('approved', 'retired')]),
    reviewed('mapped', [mapping('approved', 'active', 'supporting')]), reviewed('unsupported', [mapping()]),
    { ...reviewed(), resolution_rationale: '' },
  ]) assert.equal(objectiveReviewComplete(objective), false)
})
test('server review blocking issues, duplicate or missing IDs cannot be counted as complete reviews', () => {
  for (const data of [
    snapshot({ units: structured, objectives: [reviewed()], issues: [issue('INACTIVE_CANONICAL_SKILLS', ['o-1'])] }),
    snapshot({ units: structured, objectives: [reviewed(), reviewed()] }),
    snapshot({ units: structured, objectives: [] }),
  ]) {
    const flow = curriculumWorkflow(data)
    assert.equal(flow.reviewedCount, 0)
    assert.equal(flow.reviewComplete, false)
  }
})
test('publication remains controlled by current server readiness and lifecycle, not source or generation requirements', () => {
  const draft = snapshot({ units: structured, objectives: [reviewed()], ready: true })
  assert.equal(curriculumWorkflow(draft).recommended, 'publish')
  assert.equal(curriculumWorkflow(draft).canSubmit, true)
  assert.equal(curriculumWorkflow(draft).canPublish, false)
  assert.equal(curriculumWorkflow({ ...draft, curriculum: { ...draft.curriculum, status: 'in_review' } }).canPublish, true)
  for (const status of ['approved', 'archived']) {
    const flow = curriculumWorkflow({ ...draft, curriculum: { ...draft.curriculum, status } })
    assert.equal(flow.canSubmit, false)
    assert.equal(flow.canPublish, false)
  }
})
test('active jobs and inconsistent snapshots block submission and publication', () => {
  const active = snapshot({ units: structured, objectives: [reviewed()], ready: true, jobs: { 'skill-mappings': job('running') } })
  assert.equal(curriculumWorkflow(active).recommended, 'alignment')
  assert.equal(curriculumWorkflow(active).canSubmit, false)
  const stale = snapshot({ status: 'in_review', units: structured, objectives: [reviewed()], ready: true, readinessRevision: revision - 1 })
  assert.equal(curriculumWorkflow(stale).canPublish, false)
  assert.ok(curriculumWorkflow(stale).steps.every(s => s.description === 'Refreshing…'))
})
test('issue links resolve only to existing stages', () => {
  assert.equal(issueStep('UNREVIEWED_SKILL_MAPPINGS'), 'alignment')
  assert.equal(issueStep('INCOMPLETE_STRUCTURE'), 'outline')
  assert.equal(issueStep('UNKNOWN'), 'publish')
  assert.equal(authoringStep('details'), null)
})
test('authoring step URLs and legacy review routes are role-scoped', () => {
  for (const step of ['sources', 'outline', 'dependencies', 'alignment', 'publish', 'details', 'structure', 'prerequisites', 'mappings']) {
    assert.ok(parseWorkspacePath('/teach/' + schoolId + '/curricula/' + curriculumId + '/edit/' + step))
    assert.equal(parseWorkspacePath('/learn/curricula/' + curriculumId + '/edit/' + step), null)
  }
  assert.ok(parseWorkspacePath('/admin/' + schoolId + '/curricula/new'))
  assert.equal(parseWorkspacePath('/parent/curricula/new'), null)
})
test('queued extraction uses only the revision returned by successful upload', async () => {
  const calls = []
  const uploaded = { source: source(), draft_revision: revision + 1 }
  const result = await uploadAndQueueExtraction(async () => uploaded, async (...args) => calls.push(args))
  assert.equal(result.status, 'queued')
  assert.deepEqual(calls, [[sourceId, revision + 1]])
})
test('failed upload never queues; extraction failure retains the successful upload', async () => {
  let calls = 0
  await assert.rejects(uploadAndQueueExtraction(async () => { throw new Error('duplicate') }, async () => { calls++ }))
  assert.equal(calls, 0)
  const uploaded = { source: source(), draft_revision: revision + 1 }
  const result = await uploadAndQueueExtraction(async () => uploaded, async () => { throw new Error('queue unavailable') })
  assert.equal(result.status, 'queue_failed')
  assert.deepEqual(result.uploaded, uploaded)
  assert.equal(result.error.message, 'queue unavailable')
})
test('already processing or extracted upload is not queued a second time', async () => {
  let calls = 0
  for (const state of ['extracted', 'processing']) {
    const result = await uploadAndQueueExtraction(async () => ({ source: source(state), draft_revision: revision }), async () => { calls++ })
    assert.equal(result.status, 'already_prepared')
  }
  assert.equal(calls, 0)
})
