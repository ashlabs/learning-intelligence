import { useEffect, useState } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import {
  loadAssociatedCurricula,
  loadContexts,
} from '../services/api'
import type {
  CurriculumEntry,
  Learner,
  LearningContext,
} from '../services/api'
import { CurriculumUnits } from './CurriculumUnits'
import { ParentSkillOverview } from './ParentSkillOverview'
import { selectLinkedLearner } from '../services/parentDashboard'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; message: string }

function CurriculumBrowser({
  learnerId,
  context,
  onBack,
}: {
  learnerId: string
  context: LearningContext
  onBack: () => void
}) {
  const [state, setState] = useState<LoadState<CurriculumEntry[]>>({
    status: 'loading',
  })

  useEffect(() => {
    let cancelled = false

    loadAssociatedCurricula(learnerId, context.context_id)
      .then((data) => {
        if (data.some(({ association, published }) =>
          association.learning_context_id !== context.context_id ||
          (published && published.curriculum.curriculum_id !== association.curriculum_id))) {
          throw new Error('Curriculum scope mismatch')
        }
        if (!cancelled) setState({ status: 'ready', data })
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setState({
            status: 'error',
            message: error instanceof Error ? error.message : 'Unable to load curricula',
          })
        }
      })

    return () => {
      cancelled = true
    }
  }, [learnerId, context.context_id])

  return (
    <section className="workspace-section">
      <button className="text-button" onClick={onBack}>
        ← Child overview
      </button>

      <h2>{context.display_name}</h2>

      {state.status === 'loading' && <p role="status">Loading curricula…</p>}

      {state.status === 'error' && (
        <p className="error-message" role="alert">{state.message}</p>
      )}

      {state.status === 'ready' && state.data.length === 0 && (
        <p className="empty-state">No curricula associated with this context.</p>
      )}

      {state.status === 'ready' &&
        state.data.map(({ association, published, error }) => (
          <article
            key={association.curriculum_association_id}
            className="curriculum-panel"
          >
            {published ? (
              <>
                <h3>{published.curriculum.title}</h3>
                <p>
                  {published.curriculum.subject} · Revision{' '}
                  {published.curriculum.draft_revision} · {association.status}
                </p>

                {association.start_date && <p>Starts: {association.start_date}</p>}
                {association.end_date && <p>Target completion: {association.end_date}</p>}

                <CurriculumUnits
                  key={`${association.curriculum_association_id}-${published.curriculum.draft_revision}`}
                  learnerId={learnerId}
                  contextId={context.context_id}
                  associationId={association.curriculum_association_id}
                  published={published}
                  unitMilestones={association.unit_milestones}
                  showHistory={false}
                />
              </>
            ) : (
              <p className="error-message">
                Unable to retrieve published curriculum: {error}
              </p>
            )}
          </article>
        ))}
    </section>
  )
}

function ContextBrowser({ learner }: { learner: Learner }) {
  const [state, setState] = useState<LoadState<LearningContext[]>>({
    status: 'loading',
  })

  const [refresh, setRefresh] = useState(0)
  const { parts, go } = useWorkspaceNavigation()
  const requestedContext = parts[2] === 'contexts' ? parts[3] : null
  const selectedContext = state.status === 'ready' ? state.data.find((item) => item.context_id === requestedContext) : undefined
  const learnerPath = ['learners', learner.learner_id]
  const curriculumDetail = parts[2] === 'curricula'

  useEffect(() => {
    let cancelled = false

    loadContexts(learner.learner_id)
      .then((data) => {
        if (data.some((context) => context.learner_id !== learner.learner_id)) {
          throw new Error('Learning context scope mismatch')
        }
        if (!cancelled) setState({ status: 'ready', data })
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setState({
            status: 'error',
            message: error instanceof Error ? error.message : 'Unable to load contexts',
          })
        }
      })

    return () => {
      cancelled = true
    }
  }, [learner.learner_id, refresh])

  return (
    <section>
      {learner.status === 'archived' && curriculumDetail && <p role="alert">This progress page is unavailable for an archived learner. <button className="text-button" onClick={() => go(learnerPath)}>Return to child overview</button></p>}
      {learner.status === 'archived' && <p className="parent-coverage-note">Archived learner profile. Current recommendations and assigned checks are not displayed. You can browse available learning contexts below.</p>}

      {state.status === 'ready' && requestedContext && !selectedContext && <p role="alert" className="error-message">This context is not available for the selected learner.</p>}
      {selectedContext ? (
        <CurriculumBrowser
          key={selectedContext.context_id}
          learnerId={learner.learner_id}
          context={selectedContext}
          onBack={() => go(learnerPath)}
        />
      ) : (
        <div className="workspace-section">
          {state.status === 'ready' && learner.status === 'active' && !requestedContext && (
            <ParentSkillOverview learnerId={learner.learner_id} contexts={state.data} onRefresh={() => {
              setState({ status: 'loading' }); setRefresh((value) => value + 1)
            }} />
          )}

          {state.status === 'loading' && <p role="status">Loading contexts…</p>}

          {state.status === 'error' && (
            <><p className="error-message" role="alert">{state.message}</p>
              <button className="secondary-button" onClick={() => {
                setState({ status: 'loading' }); setRefresh((value) => value + 1)
              }}>Retry</button></>
          )}

          {state.status === 'ready' && state.data.length === 0 && (
            <p className="empty-state">No learning contexts configured.</p>
          )}

          {state.status === 'ready' && state.data.length > 0 && !curriculumDetail && (
            <details className="parent-context-details">
            <summary>Learning contexts and historical curricula</summary>
            <ul className="learner-list">
              {state.data.map((context) => (
                <li key={context.context_id}>
                  <button
                    className="learner-row browse-row"
                    onClick={() => go([...learnerPath, 'contexts', context.context_id])}
                  >
                    <span className="learner-details">
                      <span className="row-title">{context.display_name}</span>
                      <span className="row-subtitle">
                        {context.provider_name ??
                          context.context_type.replace(/_/g, ' ')}
                      </span>
                    </span>

                    <span className="learner-status">{context.status}</span>
                    <span aria-hidden="true">›</span>
                  </button>
                </li>
              ))}
            </ul>
            </details>
          )}
        </div>
      )}
    </section>
  )
}

export default function LearnerBrowser({
  learners,
}: {
  learners: Learner[]
}) {
  const { parts, go } = useWorkspaceNavigation()
  const requested = parts[0] === 'learners' ? parts[1] : null
  const learner = requested ? learners.find((item) => item.learner_id === requested) : selectLinkedLearner(learners, null)
  useEffect(() => {
    if (!requested && learner) go(['learners', learner.learner_id], '', true)
  }, [requested, learner, go])

  return (
    <section>
      <div className="parent-dashboard-heading">
        <div className="page-heading">
          <h1>Parent dashboard</h1>
          {learner && <p>{learner.display_name}{learner.status === 'archived' && ' · Archived'}</p>}
        </div>
        {learners.length > 1 && <label className="parent-child-select">
          Child
          <select value={learner?.learner_id ?? ''} onChange={(event) => {
            if (learners.some((item) => item.learner_id === event.target.value)) go(['learners', event.target.value])
          }}>
            {learners.map((item) => <option key={item.learner_id} value={item.learner_id}>
              {item.display_name}{item.status === 'archived' ? ' (archived)' : ''}
            </option>)}
          </select>
        </label>}
      </div>
      {learner ? <ContextBrowser key={learner.learner_id} learner={learner} /> :
        <><p className="empty-state">{requested ? "This learner is not linked to your account." : "No linked learner profiles are associated with this account."}</p>{requested && <button className="text-button" onClick={() => go([])}>Return to child overview</button>}</>}
    </section>
  )
}
