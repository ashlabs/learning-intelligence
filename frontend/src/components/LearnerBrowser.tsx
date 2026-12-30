import { useEffect, useState } from 'react'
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
        ← Learning contexts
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
                  {published.curriculum.draft_revision}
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

function ContextBrowser({
  learner,
  onBack,
}: {
  learner: Learner
  onBack: () => void
}) {
  const [state, setState] = useState<LoadState<LearningContext[]>>({
    status: 'loading',
  })

  const [selectedContext, setSelectedContext] =
    useState<LearningContext | null>(null)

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
  }, [learner.learner_id])

  return (
    <section>
      <button className="text-button" onClick={onBack}>
        ← Linked learners
      </button>

      <h1>{learner.display_name}</h1>

      {selectedContext ? (
        <CurriculumBrowser
          key={selectedContext.context_id}
          learnerId={learner.learner_id}
          context={selectedContext}
          onBack={() => setSelectedContext(null)}
        />
      ) : (
        <div className="workspace-section">
          {state.status === 'ready' && learner.status === 'active' && (
            <ParentSkillOverview learnerId={learner.learner_id} contexts={state.data} />
          )}
          <h2>Learning contexts</h2>

          {state.status === 'loading' && <p role="status">Loading contexts…</p>}

          {state.status === 'error' && (
            <p className="error-message" role="alert">{state.message}</p>
          )}

          {state.status === 'ready' && state.data.length === 0 && (
            <p className="empty-state">No learning contexts configured.</p>
          )}

          {state.status === 'ready' && (
            <ul className="learner-list">
              {state.data.map((context) => (
                <li key={context.context_id}>
                  <button
                    className="learner-row browse-row"
                    onClick={() => setSelectedContext(context)}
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
  const [selectedLearner, setSelectedLearner] = useState<Learner | null>(null)

  if (selectedLearner) {
    return (
      <ContextBrowser
        key={selectedLearner.learner_id}
        learner={selectedLearner}
        onBack={() => setSelectedLearner(null)}
      />
    )
  }

  return (
    <section>
      <div className="page-heading">
        <h1>Parent dashboard</h1>
        <p>Select a linked learner to view their skill progress, recommendations and curricula.</p>
      </div>

      {learners.length === 0 ? (
        <p className="empty-state">
          No learner profiles are associated with this account.
        </p>
      ) : (
        <ul className="learner-list">
          {learners.map((learner) => (
            <li key={learner.learner_id}>
              <button
                className="learner-row browse-row"
                onClick={() => setSelectedLearner(learner)}
              >
                <span className="learner-avatar" aria-hidden="true">
                  {learner.display_name.slice(0, 1).toUpperCase()}
                </span>

                <span className="learner-details">
                  <span className="row-title">{learner.display_name}</span>
                  <span className="row-subtitle">{learner.timezone}</span>
                </span>

                <span className="learner-status">{learner.status}</span>
                <span aria-hidden="true">›</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}