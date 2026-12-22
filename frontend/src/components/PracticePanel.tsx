import { useState } from 'react'
import {
  requestPracticeAssistance,
  requestPracticeTutoring,
  startPractice,
  submitPracticeAnswer,
  retryPracticeEvidence,
} from '../services/assessment'
import type {
  AssessmentAttempt,
  AssessmentItem,
  AssessmentPresentation,
  AssistanceEvent,
  LearnerAnswer,
  PresentationScope,
  TutorSession,
} from '../services/assessment'

export interface PracticeTarget {
  objectiveId: string
  objectiveTitle: string
  skillId: string
  skillCode: string
  alignment: 'Direct' | 'Partial'
}

type PendingAction =
  | { kind: 'attempt'; id: string; answer: LearnerAnswer }
  | { kind: 'assistance'; id: string }
  | {
      kind: 'tutor'
      id: string
      expectedTurn: number
      response: string | null
    }

interface Props {
  scope: PresentationScope
  revision: number
  target: PracticeTarget
  onBack: () => void
}

const assistanceLabels = [
  'Use a hint',
  'Get a conceptual hint',
  'Get a procedural hint',
  'Show worked explanation',
]

export function PracticePanel({
  scope,
  revision,
  target,
  onBack,
}: Props) {
  const [difficulty, setDifficulty] =
    useState<AssessmentItem['difficulty']>('standard')

  const [allowRepeat, setAllowRepeat] = useState(false)
  const [presentation, setPresentation] =
    useState<AssessmentPresentation | null>(null)

  const [answer, setAnswer] = useState('')
  const [attempt, setAttempt] = useState<AssessmentAttempt | null>(null)
  const [pendingEvidence, setPendingEvidence] = useState<AssessmentAttempt[]>([])

  const [assistance, setAssistance] = useState<AssistanceEvent[]>([])
  const [tutor, setTutor] = useState<TutorSession | null>(null)
  const [tutorResponse, setTutorResponse] = useState('')
  const [pending, setPending] = useState<PendingAction | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const completed =
    attempt?.grading_status === 'verified' &&
    attempt.is_correct === true

  async function begin() {
    if (busy) return

    setBusy(true)
    setError('')

    try {
      const result = await startPractice(scope, {
        curriculum_revision: revision,
        objective_id: target.objectiveId,
        skill_id: target.skillId,
        difficulty,
        activity_type: 'practice',
        allow_repeat: allowRepeat,
      })

      setPresentation(result)
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : 'Unable to start practice.',
      )
    } finally {
      setBusy(false)
    }
  }

  function trackEvidence(result: AssessmentAttempt) {
    setPendingEvidence((previous) => {
      const remaining = previous.filter(
        (item) =>
          item.assessment_attempt_id !== result.assessment_attempt_id,
      )

      return result.evidence_status === 'pending'
        ? [...remaining, result]
        : remaining
    })
  }

  async function retryEvidence(item: AssessmentAttempt) {
    if (!presentation || busy || pending) return

    setBusy(true)
    setError('')

    try {
      const result = await retryPracticeEvidence(
        scope,
        presentation.presentation_id,
        item.assessment_attempt_id,
      )

      trackEvidence(result)

      setAttempt((previous) =>
        previous?.assessment_attempt_id === result.assessment_attempt_id
          ? result
          : previous,
      )
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : 'Unable to synchronize learning evidence.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function execute(action: PendingAction) {
    if (!presentation || busy || completed) return

    setBusy(true)
    setError('')
    setPending(action)

    try {
      if (action.kind === 'attempt') {
        const result = await submitPracticeAnswer(
          scope,
          presentation.presentation_id,
          action.id,
          action.answer,
        )

        setAttempt(result)
        trackEvidence(result)
      } else if (action.kind === 'tutor') {
        const result = await requestPracticeTutoring(
          scope,
          presentation.presentation_id,
          action.id,
          action.expectedTurn,
          action.response,
        )

        setTutor(result)
        setTutorResponse('')
      } else {
        const event = await requestPracticeAssistance(
          scope,
          presentation.presentation_id,
          action.id,
        )

        setAssistance((previous) => [
          ...previous.filter(
            (item) => item.assistance_id !== event.assistance_id,
          ),
          event,
        ])
      }

      setPending(null)
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : 'Unable to complete the request.',
      )
    } finally {
      setBusy(false)
    }
  }

  const question = presentation?.question_content
  const disabled = busy || pending !== null || completed

  return (
    <section className="practice-panel">
      <button
        className="text-button"
        disabled={busy}
        onClick={onBack}
      >
        ← Back to curriculum
      </button>

      <h3>{target.objectiveTitle}</h3>
      <p>{target.skillCode} · {target.alignment} mapping</p>

      {!presentation ? (
        <div className="question-editor">
          <label>
            Difficulty
            <select
              value={difficulty}
              disabled={busy}
              onChange={(event) =>
                setDifficulty(
                  event.target.value as AssessmentItem['difficulty'],
                )
              }
            >
              <option value="foundational">Foundational</option>
              <option value="standard">Standard</option>
              <option value="advanced">Advanced</option>
            </select>
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={allowRepeat}
              disabled={busy}
              onChange={(event) => setAllowRepeat(event.target.checked)}
            />
            Allow previously presented questions
          </label>

          <button
            className="primary-button"
            disabled={busy}
            onClick={() => void begin()}
          >
            {busy ? 'Loading question…' : 'Start practice'}
          </button>

          {error && (
            <p className="progress-note">
              Try another difficulty or explicitly allow repeat questions.
            </p>
          )}
        </div>
      ) : question && (
        <>
          <div className="practice-question">
            <span className="question-status">
              {presentation.difficulty}
            </span>

            <h3>{question.prompt}</h3>

            {question.instructions.map((instruction, index) => (
              <p key={index}>{instruction}</p>
            ))}

            <form
              className="question-editor"
              onSubmit={(event) => {
                event.preventDefault()

                if (disabled || !answer.trim()) return

                void execute({
                  kind: 'attempt',
                  id: crypto.randomUUID(),
                  answer:
                    presentation.question_type === 'multiple_choice'
                      ? { choice_id: answer }
                      : {
                        value: answer.trim(),
                        unit: question.required_unit,
                      },
                })
              }}
            >
              {presentation.question_type === 'multiple_choice' ? (
                <fieldset disabled={disabled}>
                  <legend>Select your answer</legend>

                  {question.choices.map((choice) => (
                    <label
                      className="checkbox-label"
                      key={choice.choice_id}
                    >
                      <input
                        type="radio"
                        name={`answer-${presentation.presentation_id}`}
                        value={choice.choice_id}
                        checked={answer === choice.choice_id}
                        onChange={() => setAnswer(choice.choice_id)}
                      />
                      {choice.text}
                    </label>
                  ))}
                </fieldset>
              ) : (
                <label>
                  Your answer
                  {question.required_unit
                    ? ` (${question.required_unit})`
                    : ''}
                  <input
                    value={answer}
                    maxLength={256}
                    disabled={disabled}
                    onChange={(event) => setAnswer(event.target.value)}
                  />
                </label>
              )}

              <div className="question-actions">
                <button
                  type="submit"
                  className="primary-button"
                  disabled={disabled || !answer.trim()}
                >
                  Check answer
                </button>

                {!completed && !tutor && (
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={disabled}
                    onClick={() => void execute({
                      kind: 'tutor',
                      id: crypto.randomUUID(),
                      expectedTurn: 0,
                      response: null,
                    })}
                  >
                    Work with AI tutor
                  </button>
                )}

                {!completed && assistance.length < 4 && (
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={disabled}
                    onClick={() => void execute({
                      kind: 'assistance',
                      id: crypto.randomUUID(),
                    })}
                  >
                    {assistanceLabels[assistance.length]}
                  </button>
                )}
              </div>
            </form>
          </div>

          {tutor && (
            <section className="practice-tutoring">
              <h3>AI Tutor</h3>

              <div className="tutor-conversation" aria-live="polite">
                {tutor.turns.map((turn) => (
                  <div key={turn.request_id}>
                    {turn.learner_response !== null && (
                      <div className="tutor-learner-message">
                        {turn.learner_response}
                      </div>
                    )}

                    <div className="tutor-message">
                      <p>{turn.message}</p>
                      {turn.question && <p>{turn.question}</p>}
                    </div>
                  </div>
                ))}
              </div>

              {!completed && tutor.status === 'active' && (
                <form
                  className="question-editor"
                  onSubmit={(event) => {
                    event.preventDefault()

                    if (disabled || !tutorResponse.trim()) return

                    void execute({
                      kind: 'tutor',
                      id: crypto.randomUUID(),
                      expectedTurn: tutor.turns.length,
                      response: tutorResponse.trim(),
                    })
                  }}
                >
                  <label>
                    Reply to your tutor
                    <input
                      value={tutorResponse}
                      maxLength={256}
                      disabled={disabled}
                      onChange={(event) =>
                        setTutorResponse(event.target.value)
                      }
                      placeholder="Enter your response"
                    />
                  </label>

                  <button
                    type="submit"
                    className="primary-button"
                    disabled={disabled || !tutorResponse.trim()}
                  >
                    Send
                  </button>
                </form>
              )}
            </section>
          )}

          {attempt && (
            <div
              className={`practice-feedback ${completed ? 'correct' : ''}`}
              role="status"
            >
              <strong>
                {attempt.grading_status === 'verified'
                  ? attempt.is_correct
                    ? 'Correct!'
                    : 'Not quite. Try again.'
                  : attempt.grading_status === 'invalid'
                    ? 'Check your answer format.'
                    : 'Your answer could not be verified.'}
              </strong>

              <p>Response classification: {attempt.assistance_status}</p>

              {attempt.evidence_status === 'submitted' && (
                <p>Learning evidence recorded.</p>
              )}

              {attempt.evidence_status === 'not_eligible' && (
                <p>No learning evidence recorded for this response.</p>
              )}
            </div>
          )}

          {pendingEvidence.length > 0 && (
            <div className="practice-feedback">
              <strong>Learning evidence pending</strong>

              <p>
                Your responses are saved. Synchronize the remaining
                evidence before leaving this practice if possible.
              </p>

              {pendingEvidence.map((item) => {
                const blocked = [
                  'access_denied',
                  'scope_not_found',
                  'evidence_conflict',
                  'invalid_evidence',
                ].includes(item.evidence_error_code ?? '')

                return (
                  <div
                    className="question-actions"
                    key={item.assessment_attempt_id}
                  >
                    <span>
                      {item.is_correct ? 'Correct response' : 'Incorrect response'}
                    </span>

                    {blocked ? (
                      <p>Synchronization requires resolution.</p>
                    ) : (
                      <button
                        className="secondary-button"
                        disabled={busy || pending !== null}
                        onClick={() => void retryEvidence(item)}
                      >
                        Retry synchronization
                      </button>
                    )}
                  </div>
                )
              })}
            </div>
          )}
          {assistance.length > 0 && (
            <div className="practice-tutoring">
              <h3>Learning assistance</h3>

              {assistance.map((event) => (
                <article
                  className="tutoring-event"
                  key={event.assistance_id}
                >
                  <strong>
                    {event.assistance_type.replace(/_/g, ' ')}
                  </strong>

                  <p>{event.content.message}</p>

                  {event.content.steps.length > 0 && (
                    <ol>
                      {event.content.steps.map((step, index) => (
                        <li key={index}>{step}</li>
                      ))}
                    </ol>
                  )}
                </article>
              ))}
            </div>
          )}

          {completed && (
            <button className="secondary-button" onClick={onBack}>
              Return to curriculum
            </button>
          )}
        </>
      )}

      {busy && <p role="status">Processing…</p>}

      {error && <p className="error-message" role="alert">{error}</p>}

      {pending && !busy && (
        <button
          className="secondary-button"
          onClick={() => void execute(pending)}
        >
          Retry request
        </button>
      )}
    </section>
  )
}