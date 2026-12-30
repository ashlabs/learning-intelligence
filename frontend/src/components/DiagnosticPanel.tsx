import { useState } from 'react'
import { useAnswerFocus } from '../hooks/useAnswerFocus'
import type { buildDiagnosticPlan } from '../services/diagnostic'
import {
  requestNextActivity,
  resumeGeneratedActivity,
} from '../services/orchestration'
import type { OrchestrationResult } from '../services/orchestration'
import { retryPracticeEvidence, submitPracticeAnswer } from '../services/assessment'
import type {
  AssessmentAttempt,
  AssessmentPresentation,
  LearnerAnswer,
  PresentationScope,
} from '../services/assessment'
import type { PracticeTarget } from './PracticePanel'

interface Props {
  scope: PresentationScope
  revision: number
  assignedTitle?: string
  plan: ReturnType<typeof buildDiagnosticPlan>
  onBack: () => void
  onPractice: (target: PracticeTarget) => void
}

type Result = {
  target: PracticeTarget
  attempt: AssessmentAttempt | null
  reason?: string
}

function messageFor(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete the request.'
}

export function DiagnosticPanel({ scope, revision, plan, assignedTitle, onBack, onPractice }: Props) {
  const [phase, setPhase] = useState<'intro' | 'question' | 'summary'>('intro')
  const [index, setIndex] = useState(0)
  const [results, setResults] = useState<Result[]>([])
  const [presentation, setPresentation] = useState<AssessmentPresentation | null>(null)
  const [pendingGeneration, setPendingGeneration] = useState<OrchestrationResult | null>(null)
  const [attempt, setAttempt] = useState<AssessmentAttempt | null>(null)
  const [pendingAnswer, setPendingAnswer] = useState<{ id: string; answer: LearnerAnswer } | null>(null)
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const { targets, unsupportedObjectives } = plan
  const target = targets[index]
  const verified = attempt?.grading_status === 'verified'
  const evidencePending = verified && attempt?.evidence_status === 'pending'
  const question = presentation?.question_content
  const answerDisabled = busy || Boolean(verified) || Boolean(pendingAnswer)
  const answerInput = useAnswerFocus(
    presentation?.presentation_id, attempt?.assessment_attempt_id, answerDisabled,
  )

  function acceptActivity(result: OrchestrationResult) {
    if (result.execution_status === 'generation_pending') {
      setPendingGeneration(result)
    } else {
      setPendingGeneration(null)
      if (result.presentation) setPresentation(result.presentation)
      else setError(result.message || 'No fresh verified question is available.')
    }
  }

  async function waitForQuestion(initial: OrchestrationResult) {
    let current = initial
    const deadline = Date.now() + 90_000
    while (current.execution_status === 'generation_pending' && Date.now() < deadline) {
      setPendingGeneration(current)
      await new Promise<void>((resolve) => setTimeout(resolve, 2500))
      current = { ...current, ...await resumeGeneratedActivity(scope, revision, current) }
    }
    acceptActivity(current)
  }

  async function prepare(next: number) {
    const nextTarget = targets[next]
    if (!nextTarget) {
      setPhase('summary')
      return
    }
    setPhase('question')
    setIndex(next)
    setBusy(true)
    setPresentation(null)
    setPendingGeneration(null)
    setPendingAnswer(null)
    setAttempt(null)
    setAnswer('')
    setError('')
    try {
      const result = await requestNextActivity(scope, {
        request_id: crypto.randomUUID(),
        curriculum_revision: revision,
        objective_id: nextTarget.objectiveId,
        skill_id: nextTarget.skillId,
        presentation_id: null,
        allow_repeat: false,
        assessment_scope: 'topic',
        mode: 'diagnostic',
        requested_difficulty: 'standard',
      })
      await waitForQuestion(result)
    } catch (failure) {
      setError(messageFor(failure))
    } finally {
      setBusy(false)
    }
  }

  async function checkGeneration() {
    if (!pendingGeneration || busy) return
    setBusy(true)
    setError('')
    try {
      await waitForQuestion(pendingGeneration)
    } catch (failure) {
      setError(messageFor(failure))
    } finally {
      setBusy(false)
    }
  }

  async function submit() {
    if (!presentation || !question || busy || verified || (!pendingAnswer && !answer.trim())) return
    const request = pendingAnswer ?? {
      id: crypto.randomUUID(),
      answer: presentation.question_type === 'multiple_choice'
        ? { choice_id: answer }
        : { value: answer.trim(), unit: question.required_unit },
    }
    setPendingAnswer(request)
    setBusy(true)
    setError('')
    try {
      const result = await submitPracticeAnswer(scope, presentation.presentation_id, request.id, request.answer)
      setAttempt(result)
      setPendingAnswer(null)
      if (result.grading_status !== 'verified') {
        setError(result.grading_status === 'invalid'
          ? 'Enter a valid answer or skip this question.'
          : 'This response could not be verified. You can skip this question.')
      } else if (result.evidence_status !== 'pending') {
        await recordAndContinue({ target, attempt: result })
      }
    } catch (failure) {
      // Retain the same identifier and answer; a network error might follow a committed grade.
      setError(messageFor(failure))
    } finally {
      setBusy(false)
    }
  }

  async function synchronize() {
    if (!presentation || !attempt || !evidencePending || busy) return
    setBusy(true)
    setError('')
    try {
      const result = await retryPracticeEvidence(scope, presentation.presentation_id, attempt.assessment_attempt_id)
      setAttempt(result)
      if (result.evidence_status === 'pending') {
        setError('Learning evidence is not synchronized yet.')
      } else if (result.grading_status === 'verified') {
        await recordAndContinue({ target, attempt: result })
      } else {
        setError('This response could not be verified.')
      }
    } catch (failure) {
      setError(messageFor(failure))
    } finally {
      setBusy(false)
    }
  }

  async function recordAndContinue(result: Result) {
    // Use the response returned by the server rather than waiting for React state.
    setResults((previous) => [...previous, result])
    await prepare(index + 1)
  }

  function skipQuestion() {
    if (busy || pendingAnswer || evidencePending || verified) return
    void recordAndContinue({
      target,
      attempt: null,
      reason: presentation ? 'Question skipped' : 'No verified question available',
    })
  }

  const completed = results.filter((result) => result.attempt !== null)
  const correct = completed.filter((result) => result.attempt?.is_correct === true)
  const independent = completed.filter((result) => result.attempt?.assistance_status === 'independent')
  const review = completed.filter((result) => result.attempt?.is_correct === false)

  return (
    <section className="practice-panel">
      <header className="practice-heading">
        <button className="text-button" disabled={busy} onClick={onBack}>← Back to curriculum</button>
        <h2>{assignedTitle ?? 'Diagnostic assessment'}</h2>
      </header>

      {phase === 'intro' && (
        <article className="curriculum-panel">
          <h3>{assignedTitle ? 'Complete your assigned skill check' : 'Check your starting point'}</h3>
          <p>One new standard-difficulty question for each of {targets.length} supported skills.
            Answer without assistance; a wrong answer is fine and helps identify what to practice.</p>
          {unsupportedObjectives > 0 && (
            <p className="progress-note">{unsupportedObjectives} curriculum objectives have no approved assessment
              mapping and are not assessed here.</p>
          )}
          <p className="progress-note">This is a short skill check, not a mastery score for the full curriculum.</p>
          <button className="primary-button" disabled={!targets.length} onClick={() => void prepare(0)}>
            {assignedTitle ? 'Start check' : 'Start diagnostic'}
          </button>
        </article>
      )}

      {phase === 'question' && target && (
        <article className="curriculum-panel practice-question">
          <div className="practice-question-meta">
            <span>Question {index + 1} of {targets.length}</span>
            <span className="practice-level">Standard</span>
          </div>
          <progress aria-label="Diagnostic progress" value={results.length} max={targets.length} />
          <p>{target.objectiveTitle} · {target.alignment === 'Partial' ? 'Related skill' : 'Direct skill'}</p>

          {!presentation && (
            <>
              {busy ? <p role="status">Preparing a fresh verified question…</p> : (
                <>
                  {pendingGeneration ? (
                    <button className="secondary-button" onClick={() => void checkGeneration()}>
                      Check question availability
                    </button>
                  ) : (
                    <button className="secondary-button" onClick={() => void prepare(index)}>
                      Try again
                    </button>
                  )}
                  <button className="text-button" onClick={skipQuestion}>Skip skill</button>
                </>
              )}
            </>
          )}

          {presentation && question && (
            <>
              <div className="practice-prompt">
                <h3>{question.prompt}</h3>
                {question.instructions.map((instruction, i) => <p key={i}>{instruction}</p>)}
              </div>
              <form className="question-editor" onSubmit={(event) => { event.preventDefault(); void submit() }}>
                {presentation.question_type === 'multiple_choice' ? (
                  <fieldset disabled={answerDisabled}>
                    <legend>Select your answer</legend>
                    {question.choices.map((choice, choiceIndex) => (
                      <label className="checkbox-label" key={choice.choice_id}>
                        <input ref={choiceIndex === 0 ? answerInput : undefined} type="radio"
                          name={presentation.presentation_id} value={choice.choice_id}
                          checked={answer === choice.choice_id} onChange={(event) => setAnswer(event.target.value)} />
                        {choice.text}
                      </label>
                    ))}
                  </fieldset>
                ) : (
                  <label className="school-field">
                    Answer {question.required_unit && `(${question.required_unit})`}
                    <input ref={answerInput} value={answer} disabled={answerDisabled}
                      onChange={(event) => setAnswer(event.target.value)} />
                  </label>
                )}
                {!verified && (
                  <button type="submit" className="primary-button" disabled={busy || !answer.trim()}>
                    {busy ? 'Checking…' : pendingAnswer ? 'Retry submission' : 'Submit answer'}
                  </button>
                )}
              </form>

              {evidencePending && (
                <div className="practice-feedback">
                  <p><strong>Response recorded.</strong> Learning evidence is waiting to synchronize.</p>
                  <button className="secondary-button" disabled={busy} onClick={() => void synchronize()}>
                    {busy ? 'Synchronizing…' : 'Synchronize evidence'}
                  </button>
                </div>
              )}
              {!verified && !pendingAnswer && (
                <button className="text-button" disabled={busy} onClick={skipQuestion}>Skip question</button>
              )}
            </>
          )}
          {error && <p role="alert" className="error-message">{error}</p>}
        </article>
      )}

      {phase === 'summary' && (
        <article className="curriculum-panel">
          <h3>{assignedTitle ? 'This attempt’s results' : 'Diagnostic results'}</h3>
          {assignedTitle && <p className="progress-note">Return to the curriculum to view the recorded assigned check results. Only qualifying responses within the assignment window count.</p>}
          {completed.length > 0
            ? <p><strong>{correct.length} of {completed.length}</strong> verified responses correct.</p>
            : <p>No verified responses recorded.</p>}
          <p>{completed.length} of {targets.length} skills checked · {targets.length - completed.length} unassessed</p>
          <p className="progress-note">{independent.length} responses classified as independent by the evidence service.
            One response does not establish proficiency. Related skills do not establish full objective mastery.</p>
          {review.length > 0 && <p>Practice is recommended for {review.length} checked skill(s).</p>}
          <h4>Results by skill</h4>
          <ul className="learner-list">
            {[...results].sort((a, b) => Number(b.attempt?.is_correct === false) - Number(a.attempt?.is_correct === false)).map((result) => (
              <li className="learner-row" key={result.target.skillId}>
                <span className="learner-details">
                  <strong>{result.target.objectiveTitle}</strong>
                  <span className="progress-note">{result.target.skillCode} · {result.target.alignment} · {
                    result.attempt === null ? result.reason
                      : result.attempt.is_correct ? 'Correct response' : 'Practice recommended'
                  }</span>
                </span>
                {result.attempt?.is_correct === false && (
                  <button className="secondary-button" onClick={() => onPractice(result.target)}>
                    Practice
                  </button>
                )}
              </li>
            ))}
          </ul>
          {unsupportedObjectives > 0 && <p className="progress-note">{unsupportedObjectives} unmapped objectives
            remain outside diagnostic coverage.</p>}
          <button className="primary-button" onClick={onBack}>Return to curriculum</button>
        </article>
      )}
    </section>
  )
}
