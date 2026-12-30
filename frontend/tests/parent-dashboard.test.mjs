import test from 'node:test'
import assert from 'node:assert/strict'
import { selectLinkedLearner, parentCoverage, currentParentRecommendations, parentMilestones, parentCheckGroups } from '../src/services/parentDashboard.ts'

const today = '2026-12-29'
const context = { context_id:'ctx',learner_id:'l',display_name:'School',status:'active' }
const published = {curriculum:{curriculum_id:'c',title:'Math',draft_revision:4},
  structure:{units:[{unit_id:'u',title:'Fractions',topics:[{topic_id:'t',title:'Add',objectives:[{objective_id:'o',title:'Add fractions'}]}]}]}}
function fixture(id='a', milestone='2027-01-05', end='2027-03-01') {
  const association={curriculum_association_id:id,learning_context_id:context.context_id,curriculum_id:'c',status:'active',
    end_date:end,unit_milestones:[{unit_id:'u',target_date:milestone}]}
  const progress={learner_id:'l',context_id:'ctx',curriculum_association_id:id,curriculum_id:'c',curriculum_revision:4,
    objectives:[{objective_id:'o',direct_skill_progress:[{skill_id:'s',skill_code:'MATH-004',state:null}],partial_skill_progress:[]}]}
  return { context, association, published, progress }
}
function entry(f) { return {association:f.association,published:f.published,error:null} }

test('selected child must belong to the current linked list; active profiles are preferred', () => {
  const a={learner_id:'a',status:'archived'},b={learner_id:'b',status:'active'}
  assert.equal(selectLinkedLearner([a,b],null),b)
  assert.equal(selectLinkedLearner([a,b],'a'),a)
  assert.equal(selectLinkedLearner([a,b],'unlinked'),b)
  assert.equal(selectLinkedLearner([], 'a'),null)
})
test('coverage excludes inactive, mismatched, missing and duplicated assignments', () => {
  const f=fixture()
  const result=parentCoverage('l',[
    {context,entries:[entry(f),{...entry(f),association:{...f.association,curriculum_association_id:'b',status:'archived'}},
      {...entry(f),association:{...f.association,curriculum_association_id:'c',learning_context_id:'wrong'}},
      {...entry(f),association:{...f.association,curriculum_association_id:'d'},published:null}]},
    {context:{...context,learner_id:'other'},entries:[entry(f)]},
    {context:{...context,status:'archived'},entries:[entry(f)]},
  ])
  assert.equal(result.curricula.length,1)
  assert.equal(result.incomplete,true)
  assert.deepEqual(parentCoverage('l',[{context,entries:[entry(f),entry(f)]}]),{curricula:[],incomplete:true})
  assert.deepEqual(parentCoverage('l',[{context,entries:[]}]),{curricula:[],incomplete:false})
})
test('future assignment recommendations are deferred; related and direct alignment stay distinct', () => {
  const a=fixture()
  const profile={skills:[{skillId:'s',skillCode:'MATH-004',skillName:'Fractions',state:null,
    curriculumCount:1,directCurriculumCount:1,curricula:[{curriculumId:'c',revision:4,title:'Math',contexts:['School'],directObjectives:1,relatedObjectives:0}]}]}
  assert.equal(currentParentRecommendations(profile,[a],today)[0].alignment,'direct')
  assert.deepEqual(currentParentRecommendations(profile,[{...a,association:{...a.association,start_date:'2027-01-01'}}],today),[])
  assert.deepEqual(currentParentRecommendations(profile,[{...a,published:{...published,curriculum:{...published.curriculum,draft_revision:5}}}],today),[])
  assert.deepEqual(currentParentRecommendations(profile,[{...a,context:{...context,display_name:'Different context'}}],today),[])
})
test('milestones use actual assignment dates; earlier or unavailable projections never count as open past goals', () => {
  const a=fixture('a','2026-12-20','2027-03-01'), b=fixture('b','2027-01-05','2027-02-01')
  const result=parentMilestones('l',[a,b],{a:a.progress,b:{...b.progress,curriculum_revision:3}},today)
  assert.deepEqual(result.upcoming.map(x=>x.date),['2027-01-05','2027-02-01','2027-03-01'])
  assert.equal(result.upcoming[0].available,false)
  assert.equal(result.upcoming[0].metric.total,0)
  assert.equal(result.pastOpen[0].selection.id,'u')
  assert.equal(result.pastOpen[0].metric.total,1)
  assert.equal(parentMilestones('l',[a],{},today).pastOpen.length,0)
  assert.equal(parentMilestones('l',[{...a,context:{...context,learner_id:'other'}}],{a:a.progress},today).upcoming.length,0)
})
test('verified attained direct goals do not appear as past open targets', () => {
  const a=fixture('a','2026-12-20','2027-03-01')
  a.progress.objectives[0].direct_skill_progress[0].state={criterion_attained_at:'2026-12-25'}
  assert.equal(parentMilestones('l',[a],{a:a.progress},today).pastOpen.length,0)
})
test('assigned checks keep earlier revisions and closed results out of current work', () => {
  const a=fixture()
  const open={check_id:'1',title:'Check',current_revision:true,curriculum_revision:4,closed_at:null,assigned_at:'2026-12-29'}
  const result=parentCheckGroups([{curriculum:a,checks:[open,{...open,check_id:'2',closed_at:'2026-12-29'},
    {...open,check_id:'3',curriculum_revision:3},{...open,check_id:'4',current_revision:false}]},
    {curriculum:fixture('b'),checks:null}])
  assert.deepEqual(result.current.map(x=>x.check.check_id),['1'])
  assert.equal(result.history.length,3)
  assert.equal(result.history.find(x=>x.check.check_id==='3').check.current_revision,false)
  assert.equal(result.unavailable,1)
})
