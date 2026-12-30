import { useEffect, useState } from 'react'
import { loadCurriculumProgress, loadLearnerSkills } from '../services/api'
import type { CurriculumProgress } from '../services/api'
import { loadCanonicalSkills } from '../services/curriculum'
import { parentRecommendations } from '../services/parentRecommendations'
import { buildSharedSkillProfile, verifyCurriculumProgressScope } from '../services/sharedSkillProfile'
import type {
  CurriculumSkillScope,
  SharedSkill,
  SharedSkillProfile as Profile,
} from '../services/sharedSkillProfile'

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | {
      status: 'ready'
      profile: Profile
      incomplete: boolean
      namesUnavailable: boolean
      projections: CurriculumProgress[]
    }

async function loadProfile(
  learnerId: string,
  scopes: CurriculumSkillScope[],
  incomplete: boolean,
): Promise<Extract<LoadState, { status: 'ready' }>> {
  const [states, catalogue, results] = await Promise.all([
    loadLearnerSkills(learnerId),
    loadCanonicalSkills().catch(() => null),
    Promise.allSettled(scopes.map(async (scope) => {
      const progress = await loadCurriculumProgress(learnerId, scope.contextId, scope.associationId)
      verifyCurriculumProgressScope(learnerId, scope, progress)
      return { scope, progress }
    })),
  ])
  const projections = results.flatMap((result) =>
    result.status === 'fulfilled' ? [result.value] : [],
  )

  return {
    status: 'ready',
    profile: buildSharedSkillProfile(learnerId, states, catalogue ?? [], projections),
    incomplete: incomplete || projections.length !== scopes.length,
    namesUnavailable: catalogue === null,
    projections: projections.map(({ progress }) => progress),
  }
}

function SkillCard({ skill, incomplete, parent }: { skill: SharedSkill; incomplete: boolean; parent: boolean }) {
  const state = skill.state
  const reached = Boolean(state?.criterion_attained_at)
  const started = Boolean(state?.total_evidence_count)
  const goal = reached ? 3 : Math.min(3, state?.current_correct_streak ?? 0)

  return (
    <article className="shared-skill-card">
      <div className="learner-progress-heading">
        <h4>{skill.skillName}</h4>
        <span>{skill.skillCode}</span>
      </div>
      <div className="learner-progress-heading">
        <strong className={reached ? 'criterion-attained' : undefined}>
          {reached ? 'Practice goal reached' : started ? 'Practice started' : 'Not started'}
        </strong>
        <span>{goal}/3</span>
      </div>
      <progress value={goal} max={3} aria-label={`${skill.skillName} practice goal`} />
      <p className="progress-note">
        {state?.eligible_opportunity_count ?? 0} eligible practice opportunities
        {' · '}{state?.total_evidence_count ?? 0} skill evidence records
      </p>
      {skill.curricula.length > 0 ? (
        <>
          <p className="shared-skill-alignment-label">
            {skill.curriculumCount > 1 ? `Shared across ${skill.curriculumCount} curricula` : 'Used in curriculum'}
            {reached && skill.directCurriculumCount > 1 && (
              <span className="criterion-attained"> · Shared direct goal reached</span>
            )}
          </p>
          <ul className="shared-skill-alignments">
            {skill.curricula.map((curriculum) => (
              <li key={`${curriculum.curriculumId}:${curriculum.revision}`}>
                <div>
                  <strong>{curriculum.title}</strong>
                  <span className="progress-note">
                    Revision {curriculum.revision} · {curriculum.contexts.join(', ')}
                  </span>
                </div>
                <span className="shared-skill-mapping">
                  {curriculum.directObjectives > 0 && (
                    <span>{curriculum.directObjectives} direct</span>
                  )}
                  {curriculum.relatedObjectives > 0 && (
                    <span>{curriculum.relatedObjectives} related</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="progress-note">
          {incomplete
            ? 'No alignment in curricula loaded so far.'
            : parent ? 'No alignment in current active curricula. Existing evidence is retained.'
              : 'No alignment in your current active curricula. Existing evidence is retained.'}
        </p>
      )}
    </article>
  )
}

export function SharedSkillProfile({
  learnerId,
  scopes,
  coverageIncomplete,
  viewer = 'learner',
  onCurriculumProgress, embedded = false,
}: {
  learnerId: string
  scopes: CurriculumSkillScope[]
  coverageIncomplete: boolean
  viewer?: 'learner' | 'parent'
  embedded?: boolean
  onCurriculumProgress?: (projections: CurriculumProgress[], summary: { profile: Profile; incomplete: boolean } | null) => void
}) {
  const [state, setState] = useState<LoadState>({ status: 'loading' })
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let cancelled = false
    loadProfile(learnerId, scopes, coverageIncomplete)
      .then((result) => {
        if (!cancelled) {
          setState(result)
          onCurriculumProgress?.(result.projections, { profile: result.profile, incomplete: result.incomplete })
        }
      })
      .catch(() => {
        if (!cancelled) {
          setState({ status: 'error', message: 'Shared skill progress is currently unavailable.' })
          onCurriculumProgress?.([], null)
        }
      })
    return () => { cancelled = true }
  }, [learnerId, scopes, coverageIncomplete, refresh, onCurriculumProgress])

  const skillDetails = state.status === 'ready' ? <>
    <p className="progress-note">The curricula shown describe where skills apply, not the source of the contributing evidence.</p>
    <div className="shared-skill-grid">
      {state.profile.skills.map((skill) => (
        <SkillCard key={skill.skillId} skill={skill} incomplete={state.incomplete} parent={viewer === 'parent'} />
      ))}
    </div>
  </> : null

  return (
    <section className={embedded ? "shared-skill-profile embedded-shared-profile" : "curriculum-panel shared-skill-profile"} aria-label="Shared skill progress">
      <div className="learner-progress-heading">
        {!embedded && <h2>{viewer === 'parent' ? 'Unified skill progress' : 'My shared skills'}</h2>}
        {((viewer === 'parent' && !embedded) || (viewer === 'learner' && embedded)) && <button className="secondary-button" disabled={state.status === 'loading'} onClick={() => {
          setState({ status: 'loading' })
          onCurriculumProgress?.([], null)
          setRefresh((previous) => previous + 1)
        }}>Refresh progress</button>}
      </div>
      {state.status === 'loading' && <p role="status">Loading skill progress…</p>}
      {state.status === 'error' && (
        <>
          <p className="error-message" role="alert">{state.message}</p>
          <button className="secondary-button" onClick={() => {
            setState({ status: 'loading' })
            setRefresh((previous) => previous + 1)
          }}>Retry</button>
        </>
      )}
      {state.status === 'ready' && (
        <>
          <p className="progress-note">
            {viewer === 'parent' ? 'Skill goals and evidence are retained across this learner’s curricula.' : 'Your skill goals and evidence are retained across curricula.'}
            {' '}Direct and related alignments remain separate; a goal does not establish full objective mastery.
          </p>
          {state.incomplete && (
            <p className="progress-note" role="status">
              Some curriculum alignments could not be loaded. Shared-curriculum counts are incomplete.
            </p>
          )}
          {state.namesUnavailable && (
            <p className="progress-note">Skill names are temporarily unavailable; showing canonical codes.</p>
          )}
          {state.profile.skills.length === 0 ? (
            <p className="progress-note">No supported mappings or skill evidence in the data loaded so far.</p>
          ) : (
            <>
              <div className="shared-skill-metrics">
                <div><strong>{state.profile.goalsReached}/{state.profile.skills.length}</strong><span>Skill goals reached</span></div>
                <div><strong>{state.profile.sharedSkills}</strong><span>Skills shared across curricula</span></div>
                <div><strong>{state.profile.sharedDirectGoalsReached}</strong><span>Shared direct goals reached</span></div>
              </div>
              {viewer === 'parent' && !embedded && <ParentRecommendations profile={state.profile} incomplete={state.incomplete} />}
              {viewer === 'parent' && embedded ? skillDetails : <details className="shared-skill-details">
                <summary>View shared skill profile</summary>
                {skillDetails}
              </details>}
            </>
          )}
        </>
      )}
    </section>
  )
}

function ParentRecommendations({ profile, incomplete }: { profile: Profile; incomplete: boolean }) {
  const recommendations = parentRecommendations(profile)
  return (
    <section className="workspace-section" aria-label="Parent recommendations">
      <h3>Suggested next steps</h3>
      {recommendations.length === 0 ? (
        <p className="progress-note">{incomplete
          ? 'No recommendations based on the curriculum coverage currently available.'
          : 'No unfinished mapped practice goals in the available profile. Review the learner’s curricula for other learning objectives.'}</p>
      ) : (
        <ul className="learner-list">
          {recommendations.slice(0, 3).map(({ skill, action, detail, alignment }) => (
            <li key={skill.skillId} className="learner-row">
              <div className="learner-details">
                <strong>{skill.skillName} · {action}</strong>
                <span className="progress-note">{alignment === 'direct' ? 'Direct skill' : 'Related skill only'} · {
                  [...new Set(skill.curricula.filter((curriculum) =>
                    alignment === 'related' || curriculum.directObjectives > 0,
                  ).map((curriculum) => curriculum.title))].join(', ')
                }</span>
                <span>{detail}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="progress-note">Suggestions use available independent practice evidence and current mappings; they are not grades, risk labels or predictions of mastery.</p>
    </section>
  )
}
