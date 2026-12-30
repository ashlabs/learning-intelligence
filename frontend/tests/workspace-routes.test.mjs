import test from 'node:test'
import assert from 'node:assert/strict'
import { parseWorkspacePath, personaPath, authorizedPersona, selectionParts, routeSelection, activitySearch, readActivity, classSelectionSearch, readClassSelection, safeReturnPath } from '../src/services/workspaceRoutes.ts'

const school = '00000000-0000-4000-8000-000000000001'
const learner = '00000000-0000-4000-8000-000000000002'
const association = '00000000-0000-4000-8000-000000000003'
const unit = '00000000-0000-4000-8000-000000000004'
const skill = '00000000-0000-4000-8000-000000000005'
const student = { role: 'student', school_id: null, school_name: null }
const teacher = { role: 'teacher', school_id: school, school_name: 'School' }
const admin = { ...teacher, role: 'administrator' }
const parent = { ...student, role: 'parent' }

test('persona paths round trip and retain school scope', () => {
  for (const p of [student, teacher, admin, parent]) {
    const path = personaPath(p)
    const r = parseWorkspacePath(path)
    assert.equal(r.role, p.role)
    assert.equal(r.schoolId, p.school_id)
    assert.deepEqual(r.parts, [])
  }
})
test('learner curriculum and unit routes retain authorized association and profile identifiers', () => {
  const path = '/learn/learners/' + learner + '/curricula/' + association + '/units/' + unit
  const r = parseWorkspacePath(path)
  assert.deepEqual(r.parts, ['learners', learner, 'curricula', association, 'units', unit])
  assert.deepEqual(routeSelection(r.parts.slice(4)), { kind: 'unit', id: unit })
  assert.deepEqual(selectionParts({ kind: 'curriculum', id: association }), [])
  assert.deepEqual(selectionParts({ kind: 'topic', id: unit }), ['topics', unit])
})
test('parent context and read-only curriculum detail routes parse', () => {
  assert.ok(parseWorkspacePath('/parent/learners/' + learner + '/contexts/' + association))
  assert.ok(parseWorkspacePath('/parent/learners/' + learner + '/curricula/' + association + '/objectives/' + unit))
})
test('staff class, directory and authoring routes parse', () => {
  for (const path of [
    '/teach/' + school + '/classes/' + learner + '/checks',
    '/admin/' + school + '/classes/' + learner + '/enrollment',
    '/admin/' + school + '/parents/' + learner,
    '/teach/' + school + '/curricula/' + association + '/edit/mappings',
    '/admin/' + school + '/questions/' + association
  ]) assert.ok(parseWorkspacePath(path), path)
})
test('unknown and ambiguous routes cannot resolve a persona', () => {
  for (const path of [
    '/teach', '/admin/not-a-school', '/learn//learners/' + learner, '/learn/unknown',
    '/learn/curricula/' + association + '/edit', '/parent/classes/' + learner,
    '/teach/' + school + '/parents/' + learner, '/admin/' + school + '/classes/' + learner + '/unknown',
    '/learn/%2E%2E', '//learn', 'https://other.example/learn',
  ]) assert.equal(parseWorkspacePath(path), null, path)
})
test('role and exact institution both required', () => {
  assert.equal(authorizedPersona(parseWorkspacePath('/admin/' + school), [student, teacher, parent]), undefined)
  assert.equal(authorizedPersona(parseWorkspacePath('/teach/' + school), [{ ...teacher, school_id: learner }]), undefined)
  assert.equal(authorizedPersona(parseWorkspacePath('/teach/' + school), [teacher]), teacher)
})
test('activity links contain only identifiers and explicit activity kind', () => {
  for (const a of [{kind:'diagnostic'}, {kind:'history'}, {kind:'assigned-check',checkId:association},
    {kind:'practice',objectiveId:unit,skillId:skill,alignment:'Direct',assessment:'unit'},
    {kind:'study',objectiveId:unit,skillId:skill}]) {
    assert.deepEqual(readActivity(activitySearch(a)), a)
  }
})
test('malformed practice and check targets do not create activity routes', () => {
  assert.equal(readActivity('?activity=practice&objective=wrong&skill=' + skill + '&alignment=Direct'), null)
  assert.equal(readActivity('?activity=practice&objective=' + unit + '&skill=' + skill + '&alignment=unknown'), null)
  assert.equal(readActivity('?activity=assigned-check'), null)
})
test('teacher route selection retains curriculum revision and node', () => {
  const selection = { kind: 'objective', id: unit }
  const group = association + ':17'
  assert.deepEqual(readClassSelection(classSelectionSearch(group, selection)), {group, selection})
  assert.deepEqual(readClassSelection('?curriculum=bad&node=unknown&id=bad'), {group:null, selection:null})
})
test('sign-in return destination cannot redirect externally or retain OAuth parameters', () => {
  assert.equal(safeReturnPath('//evil.example/learn',''), null)
  assert.equal(safeReturnPath('/not-a-page',''), null)
  const path = '/learn/learners/' + learner + '/curricula/' + association
  assert.equal(safeReturnPath(path, '?activity=diagnostic&code=private&state=private&session_state=private'), path + '?activity=diagnostic')
})
