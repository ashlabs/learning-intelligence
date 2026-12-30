import { useCallback, useEffect, useMemo, useState } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { routeSelection, selectionParts } from '../services/workspaceRoutes'
import { loadAssociatedCurricula } from '../services/api'
import type { CurriculumProgress, LearningContext } from '../services/api'
import { loadParentChecks } from '../services/assessment'
import type { CurriculumSkillScope, SharedSkillProfile as Profile } from '../services/sharedSkillProfile'
import { SharedSkillProfile } from './SharedSkillProfile'
import { CurriculumUnits } from './CurriculumUnits'
import { AssignedCheckResults } from './AssignedChecks'
import { directSkillSummary, localDate, verifiedHomeProjection } from '../services/learnerHome'
import type { HomeCurriculum } from '../services/learnerHome'
import { buildCurriculumNavigation, findNavigationNode, navigationMetric, objectiveIdsForSelection } from '../services/curriculumNavigation'
import type { NavigationSelection } from '../services/curriculumNavigation'
import { currentParentRecommendations, parentCheckGroups, parentCoverage, parentMilestones } from '../services/parentDashboard'
import type { ParentCheckBatch, ParentCoverageBatch, ParentMilestone } from '../services/parentDashboard'

type Coverage = ReturnType<typeof parentCoverage>
type Detail = { curriculum: HomeCurriculum; selection?: NavigationSelection }

function Milestones({ items, onOpen }: { items: ParentMilestone[]; onOpen: (detail: Detail) => void }) {
  const [expanded, setExpanded] = useState(false)
  return <>
    <ul className="parent-milestone-list">
      {(expanded ? items : items.slice(0, 4)).map((item) => (
        <li key={`${item.curriculum.association.curriculum_association_id}:${item.selection.kind}:${item.selection.id}:${item.date}`}>
          <time dateTime={item.date}>{item.date}</time>
          <div>
            <button type="button" className="text-button" onClick={() => onOpen({ curriculum: item.curriculum, selection: item.selection })}>{item.title}</button>
            <p className="progress-note">{item.curriculum.published.curriculum.title} · {item.curriculum.context.display_name}</p>
            <p className="progress-note">{item.metric.total ? `${item.metric.reached}/${item.metric.total} direct goals reached`
              : item.available ? 'No available direct goals' : 'Progress unavailable'}</p>
            {item.available && item.metric.unavailable > 0 && <p className="progress-note">Some objective progress unavailable.</p>}
          </div>
        </li>
      ))}
    </ul>
    {items.length > 4 && <button type="button" className="text-button" onClick={() => setExpanded((value) => !value)}>
      {expanded ? 'Show fewer dates' : `Show all ${items.length} dates`}
    </button>}
  </>
}

export function ParentSkillOverview({ learnerId, contexts, onRefresh }: {
  learnerId: string
  contexts: LearningContext[]
  onRefresh?: () => void
}) {
  const [coverage, setCoverage] = useState<Coverage | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [profileLoaded, setProfileLoaded] = useState(false)
  const [progressIncomplete, setProgressIncomplete] = useState(false)
  const [projections, setProjections] = useState<Record<string, CurriculumProgress>>({})
  const [checks, setChecks] = useState<ParentCheckBatch[] | null>(null)
  const [checkRefresh, setCheckRefresh] = useState(0)
  const { parts, go } = useWorkspaceNavigation()
  const learnerPath = ['learners', learnerId]
  const associationId = parts[2] === 'curricula' ? parts[3] : null
  const selection = routeSelection(parts.slice(4))
  const curriculum = coverage?.curricula.find((item) => item.association.curriculum_association_id === associationId)
  const detail = curriculum ? { curriculum, selection } : null

  useEffect(() => {
    let cancelled = false
    async function load() {
      const batches: ParentCoverageBatch[] = []
      for (const context of contexts.filter((item) => item.status === 'active')) {
        if (context.learner_id !== learnerId) {
          batches.push({ context, entries: null })
          continue
        }
        try {
          batches.push({ context, entries: await loadAssociatedCurricula(learnerId, context.context_id) })
        } catch {
          batches.push({ context, entries: null })
        }
        if (cancelled) return
      }
      if (!cancelled) setCoverage(parentCoverage(learnerId, batches))
    }
    void load()
    return () => { cancelled = true }
  }, [learnerId, contexts, refresh])

  useEffect(() => {
    if (!coverage) return
    let cancelled = false
    async function load(curricula: HomeCurriculum[]) {
      const batches: ParentCheckBatch[] = []
      for (let offset = 0; offset < curricula.length; offset += 4) {
        batches.push(...await Promise.all(curricula.slice(offset, offset + 4).map(async (curriculum) => {
          try {
            const result = await loadParentChecks({ learnerId, contextId: curriculum.context.context_id,
              associationId: curriculum.association.curriculum_association_id })
            return { curriculum, checks: result }
          } catch {
            return { curriculum, checks: null }
          }
        })))
        if (cancelled) return
      }
      if (!cancelled) setChecks(batches)
    }
    void load(coverage.curricula)
    return () => { cancelled = true }
  }, [learnerId, coverage, checkRefresh])

  const scopes = useMemo<CurriculumSkillScope[]>(() => coverage?.curricula.map(({ context, association, published }) => ({
    associationId: association.curriculum_association_id, contextId: context.context_id, contextName: context.display_name,
    curriculumId: published.curriculum.curriculum_id, revision: published.curriculum.draft_revision,
    title: published.curriculum.title,
  })) ?? [], [coverage])
  const updateProgress = useCallback((results: CurriculumProgress[], summary: { profile: Profile; incomplete: boolean } | null) => {
    setProjections(Object.fromEntries(results.map((item) => [item.curriculum_association_id, item])))
    setProfile(summary?.profile ?? null)
    setProgressIncomplete(summary?.incomplete ?? true)
    setProfileLoaded(true)
  }, [])

  function refreshOverview() {
    if (onRefresh) { onRefresh(); return }
    setCoverage(null); setProfile(null); setProfileLoaded(false); setProgressIncomplete(false)
    setProjections({}); setChecks(null)
    setRefresh((value) => value + 1)
  }

  function open(detail: Detail) {
    go([...learnerPath, 'curricula', detail.curriculum.association.curriculum_association_id, ...selectionParts(detail.selection)])
    document.getElementById('workspace-main')?.scrollIntoView({ block: 'start' })
  }

  if (!coverage) return <p role="status">Loading curriculum coverage…</p>
  if (associationId && (!detail || (selection && !findNavigationNode(buildCurriculumNavigation(detail.curriculum.published, [], [detail.curriculum.association]), selection)))) return <>
    <p role="alert" className="error-message">This curriculum or content is not available for the linked learner.</p>
    <button className="text-button" onClick={() => go(learnerPath)}>Return to child overview</button>
  </>
  if (detail) {
    const { context, association, published } = detail.curriculum
    return <section className="parent-curriculum-detail workspace-section">
      <button className="text-button" type="button" onClick={() => go(learnerPath)}>← Child overview</button>
      <h3>{published.curriculum.title}</h3>
      <p className="progress-note">{context.display_name} · Revision {published.curriculum.draft_revision}</p>
      <CurriculumUnits learnerId={learnerId} contextId={context.context_id} associationId={association.curriculum_association_id}
        published={published} unitMilestones={association.unit_milestones} navigationSelection={detail.selection} showHistory={false} />
    </section>
  }
  const { curricula } = coverage
  const incomplete = coverage.incomplete || progressIncomplete
  const stats = directSkillSummary(profile)
  const today = localDate()
  const recommendations = profile ? currentParentRecommendations(profile, curricula, today).slice(0, 3) : []
  const milestones = parentMilestones(learnerId, curricula, projections, today)
  const checkGroups = parentCheckGroups(checks ?? [])
  const checkResult = ({ curriculum, check }: typeof checkGroups.current[number]) => (
    <li key={`${curriculum.association.curriculum_association_id}:${check.check_id}`}>
      <h4>{check.title}</h4>
      <p className="progress-note">{curriculum.published.curriculum.title} · Assigned {check.assigned_at.slice(0, 10)}</p>
      <AssignedCheckResults check={check} />
    </li>
  )

  return <div className="parent-overview">
    <div className="parent-overview-toolbar">
      <h3>Learning progress</h3>
      <button type="button" className="secondary-button" onClick={refreshOverview}>Refresh overview</button>
    </div>
    {coverage.incomplete && <p className="parent-coverage-note" role="status">Some curriculum records are unavailable. Summary counts reflect available data.</p>}
    <section className="parent-metric-strip" aria-label="Current direct skill progress">
      <div><span>Active curriculum assignments</span><strong>{curricula.length}</strong></div>
      <div><span>Direct skill goals reached</span><strong>{stats?.total ? `${stats.reached}/${stats.total}` : '—'}</strong>
        {stats && stats.total > 0 && <progress value={stats.reached} max={stats.total} aria-label="Direct skill goals reached" />}</div>
      <div><span>Direct skills with evidence</span><strong>{stats?.total ? `${stats.withEvidence}/${stats.total}` : '—'}</strong></div>
    </section>
    <p className="progress-note">Unique direct mapped skills across available curricula, not a full curriculum mastery score. Skill evidence may be shared across curricula.</p>
    {!profileLoaded && <p role="status">Loading skill progress…</p>}
    {profileLoaded && !profile && <p className="parent-coverage-note" role="status">Skill progress is currently unavailable. Refresh the overview to try again.</p>}
    {profile && stats?.total === 0 && <p className="progress-note">No current direct mapped skill goals in available records.</p>}
    {profile && incomplete && <p className="parent-coverage-note" role="status">Some skill alignments could not be loaded.</p>}

    <div className="parent-overview-grid">
      <div className="parent-main-content">
        <section aria-label="Suggested next steps">
          <h3>How you can help</h3>
          {!profileLoaded ? <p role="status">Preparing recommendations…</p> : recommendations.length ? (
            <ul className="parent-recommendations">
              {recommendations.map(({ skill, action, detail, alignment }) => (
                <li key={skill.skillId}>
                  <strong>{action}: {skill.skillName}</strong>
                  <p className="progress-note">{alignment === 'direct' ? 'Direct skill' : 'Related skill only'} · {[
                    ...new Set(skill.curricula.filter((curriculum) => alignment === 'related' || curriculum.directObjectives > 0)
                      .map((curriculum) => curriculum.title))].join(', ')}</p>
                  <p>{detail}</p>
                </li>
              ))}
            </ul>
          ) : <p>{!profile || incomplete ? 'No recommendations based on the available progress records.'
            : 'No unfinished mapped skill goals recommended for curricula that have started.'}</p>}
          <p className="progress-note">These suggestions use available practice evidence and current mappings; they are not grades or predicted mastery.</p>
        </section>

        <section>
          <h3>Curricula</h3>
          {curricula.length === 0 ? <p>No active published curricula in available records.</p> : <ul className="parent-curriculum-list">
            {curricula.map((curriculum) => {
              const { association, published, context } = curriculum
              const progress = verifiedHomeProjection(learnerId, curriculum, projections[association.curriculum_association_id])
              const metric = navigationMetric(objectiveIdsForSelection(published), [progress])
              return <li key={association.curriculum_association_id}>
                <div className="parent-curriculum-heading">
                  <div><h4>{published.curriculum.title}</h4><p className="progress-note">{context.display_name} · {published.structure.units.length} units</p></div>
                  <button className="secondary-button" onClick={() => open({ curriculum })}>View progress</button>
                </div>
                {association.start_date && association.start_date > today && <p className="progress-note">Starts {association.start_date}</p>}
                {association.end_date && <p className="progress-note">Target {association.end_date}</p>}
                {metric.total > 0 ? <div className="parent-curriculum-progress">
                  <span>Direct objective goals reached</span><strong>{metric.reached}/{metric.total}</strong>
                  <progress value={metric.reached} max={metric.total} aria-label={`${published.curriculum.title} direct objective goals reached`} />
                </div> : <p className="progress-note">{progress ? 'No available direct objective goals' : profileLoaded ? 'Progress unavailable' : 'Loading progress…'}</p>}
                {progress && metric.unavailable > 0 && <p className="progress-note">Some objective progress unavailable.</p>}
              </li>
            })}
          </ul>}
        </section>
      </div>

      <aside className="parent-overview-aside">
        <section>
          <h3>Upcoming milestones</h3>
          {milestones.upcoming.length ? <Milestones items={milestones.upcoming} onOpen={open} /> :
            <p>No upcoming dates in available assignments.</p>}
          {milestones.pastOpen.length > 0 && <><h4>Past targets with open direct goals</h4><Milestones items={milestones.pastOpen} onOpen={open} /></>}
        </section>
        <section>
          <h3>Assigned skill checks</h3>
          {!checks ? <p role="status">Loading assigned skill checks…</p> :
            <>
              {checkGroups.current.length > 0 ? <ul className="parent-check-list">{checkGroups.current.map(checkResult)}</ul> :
                <p>{checkGroups.unavailable || coverage.incomplete ? 'No open current-revision checks in available records.' : 'No open current-revision checks.'}</p>}
              {checkGroups.history.length > 0 && <details className="parent-check-history">
                <summary>Closed and earlier-revision checks ({checkGroups.history.length})</summary>
                <ul className="parent-check-list">{checkGroups.history.map(checkResult)}</ul>
              </details>}
              {checkGroups.unavailable > 0 && <p role="status" className="progress-note">Some check results are unavailable. <button className="text-button" onClick={() => {
                setChecks(null); setCheckRefresh((value) => value + 1)
              }}>Retry</button></p>}
              <p className="progress-note">Verified formative responses, not a mastery score.</p>
            </>}
        </section>
      </aside>
    </div>
    <details className="parent-shared-details">
      <summary>Detailed skill profile</summary>
      <SharedSkillProfile learnerId={learnerId} scopes={scopes} coverageIncomplete={coverage.incomplete}
        viewer="parent" embedded onCurriculumProgress={updateProgress} />
    </details>
  </div>
}
