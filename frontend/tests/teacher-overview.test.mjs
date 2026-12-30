import test from 'node:test'
import assert from 'node:assert/strict'
import { teacherProgressRows, teacherProgressSummary, teacherMilestones, filterTeacherRows, teacherCheckSummary } from '../src/services/teacherOverview.ts'

const today = '2026-12-29'
const published = {
  curriculum: {curriculum_id:'c',title:'Math',draft_revision:4},
  structure:{units:[
    {unit_id:'u1',title:'Equations',topics:[{topic_id:'t1',title:'One step',
      objectives:[{objective_id:'o1',title:'Solve equations'}]}]},
    {unit_id:'u2',title:'Fractions',topics:[{topic_id:'t2',title:'Operations',
      objectives:[{objective_id:'o2',title:'Add fractions'}]}]},
  ]},
}
function record(id, name, { reached=false, eligible=0, milestone, end, revision=4, missingProgress=false, start, missingObjective=false }={}) {
  const association = {curriculum_id:'c',curriculum_association_id:`a-${id}`,learning_context_id:`ctx-${id}`,
    status:'active', start_date:start, end_date:end, unit_milestones:milestone?[{unit_id:'u1',target_date:milestone}]:[]}
  const state = {criterion_attained_at:reached?'2026-12-26':null,total_evidence_count:eligible,
    eligible_opportunity_count:eligible,current_correct_streak:reached?3:0}
  const entry = {association,published:{...published,curriculum:{...published.curriculum,draft_revision:revision}},
    progress:missingProgress?null:{learner_id:id,context_id:association.learning_context_id,
      curriculum_association_id:association.curriculum_association_id,curriculum_id:'c',curriculum_revision:revision,
      objectives:[{objective_id:'o1',direct_skill_progress:[{skill_id:'s1',state}],partial_skill_progress:[]},
        ...(missingObjective?[]:[{objective_id:'o2',direct_skill_progress:[],partial_skill_progress:[{skill_id:'s2',state}]}])],
    }}
  return {learner:{learner_id:id,display_name:name},assignments:[entry],unavailable:false}
}
const rows = (records, selection=null) => teacherProgressRows(records,published,selection,today)

test('overview excludes related goals, unavailable progress and other revisions from denominator', () => {
  const summary=teacherProgressSummary(rows([
    record('a','A',{reached:true,eligible:3}),
    record('b','B',{eligible:4}),
    record('c','C',{missingProgress:true}),
    record('d','D',{revision:3}),
    {learner:{learner_id:'e',display_name:'E'},assignments:[],unavailable:false},
  ]))
  assert.deepEqual(summary,{available:2,unavailable:1,notAssigned:1,otherRevision:1,reached:1,total:2,checkIns:1})
})
test('tree selection scopes goal metrics while educator check-ins remain curriculum-wide', () => {
  const records=[record('a','A',{eligible:4})]
  const selected=teacherProgressSummary(rows(records,{kind:'unit',id:'u2'}))
  assert.equal(selected.total,0)
  assert.equal(selected.checkIns,1)
})
test('milestones group only equal dates and current scope, not varying dates or stale records', () => {
  const visible=rows([
    record('a','A',{milestone:'2027-01-08',end:'2027-03-01'}),
    record('b','B',{milestone:'2027-01-08',reached:true,eligible:3}),
    record('c','C',{milestone:'2027-01-09'}),
    record('d','D',{milestone:'2027-01-08',missingProgress:true}),
    record('e','E',{milestone:'2027-01-08',revision:3}),
    record('f','F',{milestone:'2026-12-27',eligible:4}),
    record('g','G',{milestone:'2026-12-28',reached:true,eligible:3}),
  ])
  const result=teacherMilestones(visible,published,today)
  assert.deepEqual(result.upcoming.map(x=>[x.date,x.learners,x.reached,x.total]),[
    ['2027-01-08',2,1,2],['2027-01-09',1,0,1],['2027-03-01',1,0,1]])
  assert.equal(result.upcoming[2].selection.kind,'curriculum')
  assert.deepEqual(result.pastOpen.map(x=>x.date),['2026-12-27'])
})
test('milestones exclude ambiguous and mismatched projections rather than treating them as late', () => {
  const a=record('a','A',{milestone:'2026-12-27'})
  a.assignments.push(a.assignments[0])
  const b=record('b','B',{milestone:'2026-12-27'})
  b.assignments[0].progress.context_id='another-context'
  assert.deepEqual(teacherMilestones(rows([a,b]),published,today),{upcoming:[],pastOpen:[]})
})
test('milestones are curriculum-wide even while a different tree node is selected', () => {
  const a=record('a','A',{milestone:'2027-01-08'})
  const result=teacherMilestones(rows([a],{kind:'unit',id:'u2'}),published,today)
  assert.equal(result.upcoming[0].total,1)
  assert.equal(result.upcoming[0].selection.id,'u1')
})
test('search and review-only filter preserve suggestion ordering without labeling missing data', () => {
  const dataset=rows([
    record('a','Alice',{eligible:4}),
    record('b','Bob',{missingProgress:true}),
    record('c','Carol',{eligible:1}),
    record('d','Aidan',{eligible:4,start:'2027-01-03'}),
  ])
  assert.deepEqual(filterTeacherRows(dataset,' a ',false).map(r=>r.learner.display_name),['Alice','Aidan','Carol'])
  assert.deepEqual(filterTeacherRows(dataset,'',true).map(r=>r.learner.display_name),['Alice'])
  assert.deepEqual(filterTeacherRows(dataset,'Bob',true),[])
})
test('check summary excludes earlier and closed checks, retains unavailable coverage', () => {
  const open={current_revision:true,curriculum_revision:4,closed_at:null,checked:1,targets:[{},{}]}
  const entries=[
    {recipient:{revision:4},checks:[open,{...open,closed_at:'2026-12-29'},{...open,curriculum_revision:3,current_revision:false}]},
    {recipient:{revision:4},checks:null},
    {recipient:{revision:4},checks:[{...open,curriculum_revision:3}]},
  ]
  assert.deepEqual(teacherCheckSummary(entries),{open:1,checked:1,targets:2,unavailable:1})
})
