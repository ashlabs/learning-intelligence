import { useEffect, useMemo, useState } from 'react'
import type { CurriculumProgress } from '../services/api'
import { loadAssignedChecks, loadPracticeHistory } from '../services/assessment'
import type { SharedSkillProfile } from '../services/sharedSkillProfile'
import { navigationMetric, objectiveIdsForSelection } from '../services/curriculumNavigation'
import {
  actionableHomeCheck, directSkillSummary, homeRecommendation, latestHomeHistory, localDate, verifiedHomeProjection,
} from '../services/learnerHome'
import type { HomeActivity, HomeCheck, HomeCurriculum, HomeHistory } from '../services/learnerHome'

interface ActivityState {
  checks: HomeCheck[]
  history: HomeHistory[]
  checksIncomplete: boolean
  historyIncomplete: boolean
}

function useHomeActivity(learnerId: string, curricula: HomeCurriculum[]) {
  const [state, setState] = useState<ActivityState | null>(null)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let cancelled = false
    async function load() {
      const result: ActivityState = { checks: [], history: [], checksIncomplete: false, historyIncomplete: false }
      // Bound the fan-out for the local demonstration. No additional requests
      // are triggered by changes to the progress projections or tree selection.
      for (let offset = 0; offset < curricula.length; offset += 4) {
        await Promise.all(curricula.slice(offset, offset + 4).map(async (curriculum) => {
          const scope = { learnerId, contextId: curriculum.context.context_id,
            associationId: curriculum.association.curriculum_association_id }
          const [checks, history] = await Promise.allSettled([
            loadAssignedChecks(scope), loadPracticeHistory(scope, 0, 1),
          ])
          if (checks.status === 'fulfilled') result.checks.push(...checks.value.filter((check) =>
            actionableHomeCheck(check, curriculum.published.curriculum.draft_revision)).map((check) => ({ curriculum, check })))
          else result.checksIncomplete = true
          if (history.status === 'fulfilled') result.history.push(...history.value.entries.map((entry) => ({ curriculum, entry })))
          else result.historyIncomplete = true
        }))
        if (cancelled) return
      }
      if (!cancelled) setState(result)
    }
    void load()
    return () => { cancelled = true }
  }, [learnerId, curricula, refresh])
  return { state, retry: () => { setState(null); setRefresh((value) => value + 1) } }
}

export function LearnerHome({
  learnerId, curricula, projections, profile, progressLoaded, incomplete, onOpen,
}: {
  learnerId: string
  curricula: HomeCurriculum[]
  projections: Readonly<Record<string, CurriculumProgress>>
  profile: SharedSkillProfile | null
  progressLoaded: boolean
  incomplete: boolean
  onOpen: (curriculum: HomeCurriculum, activity?: HomeActivity) => void
}) {
  const { state: activity, retry } = useHomeActivity(learnerId, curricula)
  const recommendation = useMemo(() => progressLoaded ? homeRecommendation(learnerId, curricula, projections, profile, localDate()) : null,
    [learnerId, curricula, projections, profile, progressLoaded])
  const stats = directSkillSummary(profile)
  const latest = latestHomeHistory(activity?.history ?? [])
  const checks = [...(activity?.checks ?? [])].sort((a, b) => a.check.assigned_at.localeCompare(b.check.assigned_at))
  const item = recommendation?.item
  const goal = item ? Math.min(3, item.state?.current_correct_streak ?? 0) : 0
  const fallback = curricula.find((curriculum) => !curriculum.association.start_date ||
    curriculum.association.start_date <= localDate()) ?? curricula[0]
  const hasCoverage = curricula.some((curriculum) =>
    verifiedHomeProjection(learnerId, curriculum, projections[curriculum.association.curriculum_association_id]))
  return (
    <div className="learner-home">
      <section className="learner-continue" aria-label="Continue learning">
        <div className="learner-continue-copy">
          <div className="learner-section-kicker">Continue learning</div>
          {recommendation && item ? (
            <>
              <h2>{item.target.objectiveTitle}</h2>
              <p>{recommendation.curriculum.published.curriculum.title} · {item.unitTitle}{item.topicTitle !== item.unitTitle && ` · ${item.topicTitle}`}</p>
              <p className="learner-next-reason">{item.target.alignment === 'Partial' ? 'Related skill practice' : 'Recommended practice'}
                {item.milestone && ` · Target: ${item.milestone}`}</p>
              <div className="learner-home-actions">
                <button className="primary-button" onClick={() => onOpen(recommendation.curriculum, { kind: 'practice', target: item.target })}>
                  {item.state?.total_evidence_count ? 'Continue practice' : 'Start practice'}
                </button>
                <button className="secondary-button" onClick={() => onOpen(recommendation.curriculum, { kind: 'study', target: item.target })}>Study first</button>
              </div>
              <p className="progress-note">Recommended from available evidence. See the curriculum learning plan for pace estimates.</p>
            </>
          ) : (
            <>
              <h2>{!curricula.length ? 'Your learning starts here' : !progressLoaded ? 'Preparing your learning plan'
                : !hasCoverage ? 'Explore your curriculum' : 'Review your learning'}</h2>
              <p>{!curricula.length ? 'No active published curricula are assigned to this profile.'
                : !progressLoaded ? 'Loading your verified learning progress…'
                  : !hasCoverage ? 'Progress is unavailable. Open a curriculum or retry your skill profile.'
                    : 'No unfinished mapped practice goals are recommended in the available evidence.'}</p>
              {fallback && <button className="primary-button" onClick={() => onOpen(fallback)}>Open curriculum</button>}
            </>
          )}
        </div>
        {item && (
          <div className="learner-current-goal">
            <h3>{item.target.alignment === 'Partial' ? 'Related skill goal' : 'Current practice goal'}</h3>
            <strong>{goal}<span> / 3</span></strong>
            <progress value={goal} max={3} aria-label="Consecutive eligible independent correct responses" />
            <p>Consecutive eligible independent correct responses</p>
          </div>
        )}
      </section>

      {stats && stats.total > 0 && (
        <section className="learner-metric-strip" aria-label="Current direct mapped skill progress">
          <div><span>Direct skill goals reached</span><strong>{stats.reached}/{stats.total}</strong></div>
          <div><span>Direct skills with evidence</span><strong>{stats.withEvidence}/{stats.total}</strong></div>
          <div><span>Direct goals remaining</span><strong>{stats.remaining}</strong></div>
          <p className="progress-note">
            Unique direct skills across available curricula, not a full curriculum mastery score.
            {incomplete && ' Some curriculum progress is unavailable.'}
          </p>
        </section>
      )}

      <div className="learner-home-grid">
        <section className="learner-home-curricula" aria-label="Your curricula">
          <h2>Your curricula</h2>
          {!curricula.length && <p className="empty-state">No active published curricula to show.</p>}
          <ul className="learner-home-list">
            {curricula.map((curriculum) => {
              const { association, published, context } = curriculum
              const progress = verifiedHomeProjection(learnerId, curriculum, projections[association.curriculum_association_id])
              const metric = navigationMetric(objectiveIdsForSelection(published), [progress])
              return (
                <li key={association.curriculum_association_id}>
                  <div className="learner-home-course-heading">
                    <div>
                      <h3>{published.curriculum.title}</h3>
                      <p>{context.display_name} · {published.structure.units.length} units</p>
                    </div>
                    <button type="button" className="secondary-button" onClick={() => onOpen(curriculum)}>Open curriculum</button>
                  </div>
                  {association.start_date && association.start_date > localDate() && <p className="progress-note">Starts: {association.start_date}</p>}
                  {association.end_date && <p className="progress-note">Target: {association.end_date}</p>}
                  {metric.total > 0 ? (
                    <div className="learner-home-course-progress">
                      <span>Direct objective goals reached</span><strong>{metric.reached}/{metric.total}</strong>
                      <progress value={metric.reached} max={metric.total} aria-label={`${published.curriculum.title} direct objective goals reached`} />
                    </div>
                  ) : <p className="progress-note">{progress ? 'No available direct objective goals' : !progressLoaded ? 'Loading progress…' : 'Progress unavailable'}</p>}
                  {progress && metric.unavailable > 0 && <p className="progress-note">Some objective progress is unavailable.</p>}
                </li>
              )
            })}
          </ul>
        </section>
        <aside className="learner-home-aside" aria-label="Assigned and recent learning">
          <section>
            <h2>Assigned work</h2>
            {!activity ? <p role="status">Loading assigned checks…</p>
              : !checks.length ? <p>{activity.checksIncomplete ? 'Assigned checks could not be fully loaded.' : 'No open assigned skill checks.'}</p>
                : <ul className="learner-home-list">
                  {checks.map(({ curriculum, check }) => (
                    <li key={`${curriculum.association.curriculum_association_id}:${check.check_id}`}>
                      <h3>{check.title}</h3><p>{curriculum.published.curriculum.title}</p>
                      <p className="progress-note">{check.checked}/{check.targets.length} skills checked</p>
                      <button type="button" className="secondary-button" onClick={() => onOpen(curriculum, { kind: 'assigned-check', checkId: check.check_id })}>
                        {check.checked ? 'Continue assigned check' : 'Start assigned check'}
                      </button>
                    </li>
                  ))}
                </ul>}
            {activity?.checksIncomplete && <p className="progress-note">Some assigned checks are unavailable.</p>}
          </section>
          <section>
            <h2>Recent learning</h2>
            {!activity ? <p role="status">Loading learning history…</p>
              : latest ? (() => {
                const { curriculum, entry } = latest
                const objective = entry.curriculum_revision === curriculum.published.curriculum.draft_revision
                  ? curriculum.published.structure.units.flatMap((unit) => unit.topics.flatMap((topic) => topic.objectives))
                    .find((item) => item.objective_id === entry.objective_id) : undefined
                const outcome = entry.grading_status !== 'verified' ? 'Not graded'
                  : entry.is_correct === true ? 'Correct response' : entry.is_correct === false ? 'Practice recommended' : 'Not graded'
                return <>
                  <h3>{objective?.title ?? (entry.curriculum_revision !== curriculum.published.curriculum.draft_revision ? 'Earlier curriculum activity' : 'Learning activity')}</h3>
                  <p>{curriculum.published.curriculum.title} · {entry.activity_type === 'diagnostic' ? 'Diagnostic' : entry.activity_type === 'reassessment' ? 'Reassessment' : 'Practice'}</p>
                  <p className="progress-note">{outcome} · {new Date(entry.submitted_at).toLocaleDateString()}</p>
                  <button type="button" className="text-button" onClick={() => onOpen(curriculum, { kind: 'history' })}>View learning history</button>
                </>
              })() : <p>{activity.historyIncomplete ? 'Learning history could not be fully loaded.' : 'No recorded learning activity yet.'}</p>}
            {activity?.historyIncomplete && <p className="progress-note">Some learning history is unavailable.</p>}
            {(activity?.historyIncomplete || activity?.checksIncomplete) &&
              <button className="text-button" type="button" onClick={retry}>Retry activity</button>}
          </section>
        </aside>
      </div>
    </div>
  )
}
