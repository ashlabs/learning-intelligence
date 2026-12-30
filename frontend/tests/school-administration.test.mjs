import test from 'node:test'
import assert from 'node:assert/strict'
import { schoolDirectory, schoolSummary, selectableClass, filterSchoolLearners, availableSchoolLearners, isAccountId } from '../src/services/schoolAdministration.ts'

const cls = (id, school = 's', active = true) => ({class_id:id,school_id:school,is_active:active,display_name:id})
const teacher = (id, account = id, role = 'teacher') => ({membership_id:id,account_id:account,role})
const learner = (id, name) => ({learner_id:id,display_name:name})

test('school counts use actual active classes, teacher accounts and unique school learners', () => {
  const directory=schoolDirectory('s',[cls('a'),cls('b','s',false)],
    [teacher('t'),teacher('x','x','administrator')],[learner('l','Learner')])
  assert.deepEqual(schoolSummary(directory),{activeClasses:1,teachers:1,learners:1})
})
test('a failed or mismatched school directory is not reported as zero', () => {
  assert.deepEqual(schoolSummary(schoolDirectory('s',null,[],[])),{activeClasses:null,teachers:0,learners:0})
  assert.deepEqual(schoolSummary(schoolDirectory('s',[cls('a','other')],null,null)),{activeClasses:null,teachers:null,learners:null})
})
test('ambiguous resource identifiers fail closed rather than providing actionable choices', () => {
  const directory=schoolDirectory('s',[cls('a'),cls('a')],[teacher('t1','a'),teacher('t2','a')],
    [learner('l','A'),learner('l','B')])
  assert.deepEqual(directory,{classes:null,teachers:null,learners:null})
  assert.equal(schoolDirectory('s',[],[teacher('t','a'),teacher('t','b')],[]).teachers,null)
})
test('only active classes belonging to the selected institution are selectable', () => {
  const classes=[cls('a'),cls('b','s',false),cls('c','other')]
  assert.equal(selectableClass(classes,'s','a'),classes[0])
  for(const id of ['b','c','missing',null]) assert.equal(selectableClass(classes,'s',id),null)
  assert.equal(selectableClass(null,'s','a'),null)
})
test('existing enrollment choices exclude students already enrolled and preserve alphabetical ordering', () => {
  const school=[learner('a','Zoe'),learner('b','Alice'),learner('c','Ben')]
  assert.deepEqual(availableSchoolLearners(school,[school[2]]).map(x=>x.learner_id),['b','a'])
  assert.equal(school.length,3)
})
test('learner directory searches names or record IDs without broadening the authorized list', () => {
  const school=[learner('ABC','Alex'),learner('XYZ','Alec'),learner('DEF','Bob')]
  assert.deepEqual(filterSchoolLearners(school,' al ').map(x=>x.learner_id),['XYZ','ABC'])
  assert.deepEqual(filterSchoolLearners(school,'abc').map(x=>x.learner_id),['ABC'])
  assert.deepEqual(filterSchoolLearners(school,'outsider'),[])
})
test('account ID validation accepts full UUIDs and rejects incomplete IDs and email addresses', () => {
  assert.equal(isAccountId(' 526acf13-07b0-424f-8a97-b9aeaadf3745 '),true)
  assert.equal(isAccountId('526ACF13-07B0-424F-8A97-B9AEAADF3745'),true)
  for (const bad of ['','526acf13','name@example.com','526acf13-07b0-424f-8a97-b9aeaadf374Z']) assert.equal(isAccountId(bad),false)
})
