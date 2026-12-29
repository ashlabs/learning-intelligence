import { useEffect, useState } from 'react'
import { loadPracticeHistory } from '../services/assessment'
import type {
  PracticeHistoryEntry,
  PracticeHistoryPage,
  PresentationScope,
} from '../services/assessment'
import type { PracticeTarget } from './PracticePanel'

const PAGE_SIZE = 20

type LoadState =
  | { status: 'loading' }
  | { status: 'ready'; data: PracticeHistoryPage }
  | { status: 'error'; message: string }

function answerText(entry: PracticeHistoryEntry): string {
  const answer = entry.submitted_answer
  if ('choice_id' in answer) {
    return entry.question_content.choices.find((choice) =>
      choice.choice_id === answer.choice_id,
    )?.text ?? answer.choice_id
  }

  return answer.unit ? `${answer.value} ${answer.unit}` : answer.value
}

export function PracticeRecapCard({
  entry, title, target, onPractice,
}: {
  entry: PracticeHistoryEntry
  title: string
  target?: PracticeTarget | null
  onPractice?: (target: PracticeTarget) => void
}) {
  const outcome = entry.grading_status !== 'verified' ? 'Not graded'
    : entry.is_correct === true ? 'Correct' : entry.is_correct === false ? 'Needs review' : 'Not graded'

  return (
    <article className="recap-card">
      <div className="learner-progress-heading">
        <span className="progress-note">{entry.activity_type === 'diagnostic' ? 'Diagnostic · ' : ''}{title}</span>
        <strong className={entry.is_correct ? 'criterion-attained' : undefined}>{outcome}</strong>
      </div>
      <h3>{entry.question_content.prompt}</h3>
      {entry.question_content.instructions.map((instruction, index) => (
        <p key={index}>{instruction}</p>
      ))}
      <p>Your answer: <strong>{answerText(entry)}</strong></p>
      <p className="progress-note">
        {entry.assistance_status === 'assisted'
          ? 'With help'
          : entry.assistance_status === 'independent'
            ? 'On your own'
            : 'Assistance not recorded'}
        {' · '}
        {new Date(entry.submitted_at).toLocaleString()}
      </p>
      {entry.presentation_status === 'completed' && entry.solution_steps.length > 0 && (
        <details className="recap-solution">
          <summary>Review worked solution</summary>
          <ol>
            {entry.solution_steps.map((step, index) => <li key={index}>{step}</li>)}
          </ol>
        </details>
      )}
      {entry.presentation_status === 'active' && (
        <p className="progress-note">Worked solutions are available after a question is completed.</p>
      )}
      {target && onPractice && (
        <button className="secondary-button practice-launch" onClick={() => onPractice(target)}>
          Practice similar questions
        </button>
      )}
    </article>
  )
}

export function PracticeHistory({
  scope,
  objectiveTitles,
  targetForEntry,
  onBack,
  onPractice,
}: {
  scope: PresentationScope
  objectiveTitles: Record<string, string>
  targetForEntry: (entry: PracticeHistoryEntry) => PracticeTarget | null
  onBack: () => void
  onPractice: (target: PracticeTarget) => void
}) {
  const [offset, setOffset] = useState(0)
  const [state, setState] = useState<LoadState>({ status: 'loading' })
  const { learnerId, contextId, associationId } = scope

  useEffect(() => {
    let cancelled = false

    loadPracticeHistory({ learnerId, contextId, associationId }, offset, PAGE_SIZE)
      .then((data) => {
        if (!cancelled) setState({ status: 'ready', data })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({
          status: 'error',
          message: error instanceof Error ? error.message : 'Unable to load learning history',
        })
      })

    return () => {
      cancelled = true
    }
  }, [learnerId, contextId, associationId, offset])

  function changePage(nextOffset: number) {
    setState({ status: 'loading' })
    setOffset(nextOffset)
  }

  return (
    <section className="practice-history">
      <button className="text-button" onClick={onBack}>← Curriculum overview</button>
      <h2>Learning history</h2>

      {state.status === 'loading' && <p role="status">Loading your learning history…</p>}
      {state.status === 'error' && <p className="error-message" role="alert">{state.message}</p>}

      {state.status === 'ready' && (
        <>
          {state.data.entries.length === 0 && <p className="empty-state">No learning attempts yet.</p>}

          {state.data.entries.map((entry) => {
            const target = targetForEntry(entry)
            const title = objectiveTitles[entry.objective_id] ?? 'Earlier curriculum activity'
            return (
              <PracticeRecapCard
                key={entry.assessment_attempt_id}
                entry={entry}
                title={title}
                target={target}
                onPractice={onPractice}
              />
            )
          })}

          {(offset > 0 || state.data.has_more) && (
            <div className="question-pagination">
              <button
                className="secondary-button"
                disabled={offset === 0}
                onClick={() => changePage(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous
              </button>
              <button
                className="secondary-button"
                disabled={!state.data.has_more}
                onClick={() => changePage(offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
