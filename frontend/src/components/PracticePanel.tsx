import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { useAnswerFocus } from '../hooks/useAnswerFocus'
import { usePracticeWindowProgress } from '../hooks/usePracticeWindowProgress'
import { questionTransition } from '../services/questionFlow'
import { PracticeWindowProgress } from './PracticeWindowProgress'
import type { PracticeWindow } from '../services/learningPlan'
import {
  requestNextActivity,
  resumeGeneratedActivity,
} from '../services/orchestration'
import type {
  ActivityMode,
  LearningTarget,
  OrchestrationResult,
} from '../services/orchestration'
import {
  requestPracticeAssistance,
  requestPracticeTutoring,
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
  assessmentScope?: 'topic' | 'unit'
  assessmentTitle?: string
  practiceWindow?: PracticeWindow
  onBack: () => void
}

const assistanceLabels = [
  'Get a hint',
  'Get another hint',
  'Get another hint',
  'Show worked solution',
]

export function PracticePanel({
  scope,
  revision,
  target,
  assessmentScope,
  assessmentTitle,
  practiceWindow,
  onBack,
}: Props) {
  const [difficulty, setDifficulty] =
    useState<'adaptive' | AssessmentItem['difficulty']>('adaptive')
  const started = useRef(false)
  const diagnostics = new URLSearchParams(window.location.search).get('diagnostics') === '1'
  const [resources, setResources] =
    useState<OrchestrationResult['resources']>([])
  const [resourceStatus, setResourceStatus] =
    useState<'idle' | 'loading' | 'ready' | 'error'>('idle')

  const [sideTab, setSideTab] = useState<'tutor' | 'resources'>('tutor')
  const helpHistory = useRef<HTMLDivElement>(null)

  const [activeTarget, setActiveTarget] = useState(target)
  const [questionNumber, setQuestionNumber] = useState(0)
  const [recommendation, setRecommendation] =
    useState<OrchestrationResult | null>(null)
  const [remainingObjectives, setRemainingObjectives] =
    useState<LearningTarget[]>([])
  const [presentation, setPresentation] =
    useState<AssessmentPresentation | null>(null)

  const [answer, setAnswer] = useState('')
  const [attempt, setAttempt] = useState<AssessmentAttempt | null>(null)
  const [pendingEvidence, setPendingEvidence] = useState<AssessmentAttempt[]>([])

  const [assistance, setAssistance] = useState<AssistanceEvent[]>([])
  const [tutor, setTutor] = useState<TutorSession | null>(null)
  const [tutorResponse, setTutorResponse] = useState('')
  const [tutorFocusRequest, setTutorFocusRequest] = useState(0)
  const focusedTutorCompletion = useRef<string | null>(null)
  const [pending, setPending] = useState<PendingAction | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [planEvidenceRefresh, setPlanEvidenceRefresh] = useState(0)
  const [autoAdvancedAttemptId, setAutoAdvancedAttemptId] = useState<string | null>(null)

  const completed =
    attempt?.grading_status === 'verified' &&
    attempt.is_correct === true

  const generationPending =
    recommendation?.execution_status === 'generation_pending'
  const activityBlocked =
    busy || generationPending || pending !== null || pendingEvidence.length > 0
  const windowSnapshot = usePracticeWindowProgress(scope.learnerId, practiceWindow, planEvidenceRefresh)
  const planAllowsPractice = !practiceWindow || (
    windowSnapshot !== null && 'progress' in windowSnapshot && !windowSnapshot.progress.reviewReady
  )
  const activityDisabled = activityBlocked || !planAllowsPractice

  function applyRecommendation(result: OrchestrationResult) {
    setRecommendation(result)

    if (result.decision.selected.action === 'study_resources') {
      setResources(result.resources)
      setResourceStatus('ready')
      setSideTab('resources')
    }

    if (result.presentation) {
      const selected = result.decision.selected.target

      if (selected.skill_id !== activeTarget.skillId) {
        setResources([])
        setResourceStatus('idle')
      }

      setActiveTarget({
        objectiveId: selected.objective_id,
        objectiveTitle: selected.title,
        skillId: selected.skill_id,
        skillCode: selected.skill_code,
        alignment: selected.alignment === 'direct' ? 'Direct' : 'Partial',
      })

      setPresentation(result.presentation)
      setDifficulty('adaptive')
      setQuestionNumber((previous) => previous + 1)
      setAttempt(null)
      setAnswer('')
      setAssistance([])
      setTutor(null)
      setTutorResponse('')

      setRemainingObjectives((previous) =>
        previous[0]?.objective_id === selected.objective_id &&
        previous[0]?.skill_id === selected.skill_id
          ? previous.slice(1)
          : result.decision.selected.assessment_plan.slice(1),
      )
    }

    if (result.tutor) {
      setSideTab('tutor')
      setTutor(result.tutor)
    }
  }

  async function waitForGeneration(
    initial: OrchestrationResult,
  ): Promise<OrchestrationResult> {
    let result = initial

    // Each poll is a small authenticated request; the generation worker remains
    // asynchronous. After 90 seconds, retain the job so the learner can resume.
    const deadline = Date.now() + 90_000

    while (Date.now() < deadline) {
      await new Promise<void>((resolve) => setTimeout(resolve, 2500))

      const progress = await resumeGeneratedActivity(scope, revision, result)
      result = { ...result, ...progress }
      setRecommendation(result)

      if (result.execution_status !== 'generation_pending') {
        return result
      }
    }

    return {
      ...result,
      message: 'Question generation is still running. Check question availability again.',
    }
  }

  async function resumeGeneration() {
    if (busy || !generationPending || !recommendation) return

    setBusy(true)
    setError('')

    try {
      applyRecommendation(await waitForGeneration(recommendation))
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : 'Unable to check question generation.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function advance(
    mode: ActivityMode = 'adaptive',
    assessmentScope: 'topic' | 'unit' = 'topic',
    nextTarget?: LearningTarget,
  ) {
    if (activityDisabled) return

    setBusy(true)
    if (mode === 'study') {
      setResourceStatus('loading')
    } else {
      setError('')
    }

    try {
      const result = await requestNextActivity(scope, {
        request_id: crypto.randomUUID(),
        curriculum_revision: revision,
        objective_id: nextTarget?.objective_id ?? activeTarget.objectiveId,
        skill_id: nextTarget?.skill_id ?? activeTarget.skillId,
        presentation_id: nextTarget
          ? null
          : presentation?.presentation_id ?? null,
        allow_repeat: false,
        assessment_scope: assessmentScope,
        mode,
        requested_difficulty: difficulty === 'adaptive' ? 'standard' : difficulty,
      })

      // On-demand resources are ancillary: don't replace the ongoing question,
      // its recommendation, or the assessment plan.
      if (mode === 'study') {
        setResources(result.resources)
        setResourceStatus(
          result.execution_status === 'requires_learner_action' ? 'error' : 'ready',
        )
        return
      }

      setRecommendation(result)

      applyRecommendation(
        result.execution_status === 'generation_pending'
          ? await waitForGeneration(result)
          : result,
      )
    } catch (failure) {
      if (mode === 'study') {
        setResourceStatus('error')
      } else {
        setError(
          failure instanceof Error
            ? failure.message
            : 'Unable to determine the next learning activity.',
        )
      }
    } finally {
      setBusy(false)
    }
  }

  // React StrictMode re-runs mount effects in development. Guard the
  // side-effectful activity request so only one presentation is requested.
  const startInitialActivity = useEffectEvent(() => {
    void advance(assessmentScope ? 'scope_reassessment' : 'adaptive', assessmentScope ?? 'topic')
  })

  useEffect(() => {
    if (started.current || !planAllowsPractice) return
    started.current = true
    startInitialActivity()
  }, [planAllowsPractice])

  function continuePractice() {
    if (remainingObjectives.length > 0) {
      void advance('objective_reassessment', assessmentScope ?? 'topic', remainingObjectives[0])
    } else if (!presentation && assessmentScope) {
      void advance('scope_reassessment', assessmentScope)
    } else {
      void advance(difficulty === 'adaptive' ? 'adaptive' : 'manual_practice')
    }
  }

  function trackEvidence(result: AssessmentAttempt) {
    if (
      practiceWindow &&
      result.grading_status === 'verified' &&
      result.evidence_status !== 'pending'
    ) {
      setPlanEvidenceRefresh((previous) => previous + 1)
    }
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
    if (!presentation || busy || generationPending || completed || !planAllowsPractice) return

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

  useEffect(() => {
    if (helpHistory.current) {
      helpHistory.current.scrollTop = helpHistory.current.scrollHeight
    }
  }, [tutor, assistance, sideTab])

  const question = presentation?.question_content
  const disabled = activityDisabled || completed
  const answerInput = useAnswerFocus(
    presentation?.presentation_id, attempt?.assessment_attempt_id, disabled,
  )
  const latestTutorTurn = tutor?.turns[tutor.turns.length - 1]
  const tutorReplyInput = useAnswerFocus(
    tutor?.presentation_id,
    latestTutorTurn ? `${latestTutorTurn.request_id}:${tutorFocusRequest}` : undefined,
    disabled || sideTab !== 'tutor' || tutor?.status !== 'active',
  )
  const readyTutorTurnId = tutor?.status === 'ready_for_answer' ? latestTutorTurn?.request_id : undefined

  // Return to the original question when the bounded guided conversation ends.
  useEffect(() => {
    if (!readyTutorTurnId || disabled || !answerInput.current ||
      focusedTutorCompletion.current === readyTutorTurnId) return
    focusedTutorCompletion.current = readyTutorTurnId
    answerInput.current.focus()
    if (answerInput.current.type !== 'radio') answerInput.current.select()
  }, [readyTutorTurnId, disabled, answerInput])

  function openTutor() {
    if (disabled || !presentation) return
    setSideTab('tutor')
    setTutorFocusRequest((value) => value + 1)
    if (!tutor) void execute({
      kind: 'tutor',
      id: crypto.randomUUID(),
      expectedTurn: 0,
      response: null,
    })
  }

  function replyToTutor(response: string) {
    if (disabled || tutor?.status !== 'active' || !response.trim()) return
    void execute({
      kind: 'tutor',
      id: crypto.randomUUID(),
      expectedTurn: tutor.turns.length,
      response: response.trim(),
    })
  }

  const attemptId = attempt?.assessment_attempt_id
  const autoAdvanceRequested = Boolean(attemptId && autoAdvancedAttemptId === attemptId)
  const transition = questionTransition({
    blocked: activityDisabled,
    hasPresentation: Boolean(presentation),
    verified: attempt?.grading_status === 'verified',
    correct: completed,
    scopeAssessment: Boolean(assessmentScope),
    remainingObjectives: remainingObjectives.length,
    requested: autoAdvanceRequested,
  })

  const advanceAfterAnswer = useEffectEvent(() => {
    if (transition !== 'automatic' || !attemptId) return
    setAutoAdvancedAttemptId(attemptId)
    continuePractice()
  })

  useEffect(() => {
    if (transition !== 'automatic') return
    const timer = window.setTimeout(() => advanceAfterAnswer(), 650)
    return () => window.clearTimeout(timer)
  }, [transition, attemptId])

  const firstQuestionUnavailable = !presentation && !busy && !generationPending &&
    (Boolean(error) || recommendation?.execution_status === 'unavailable')

  return (
    <section className="practice-panel">
      <header className="practice-heading">
        <button className="text-button" disabled={busy} onClick={onBack}>
          ← Back to curriculum
        </button>
        <h3>{assessmentTitle ? `${assessmentTitle} assessment` : activeTarget.objectiveTitle}</h3>
        {assessmentTitle && <p>{activeTarget.objectiveTitle}</p>}
      </header>

      {practiceWindow && (
        <PracticeWindowProgress
          window={practiceWindow}
          current={windowSnapshot}
          blocked={activityBlocked}
          onReview={onBack}
        />
      )}

      <div className="adaptive-practice-layout">
        <div className="adaptive-practice-main practice-question">
          {!presentation ? (
            <div aria-live="polite">
              {!planAllowsPractice ? (
                <p>{windowSnapshot ? 'Review your learning plan before continuing.' : 'Checking your practice target…'}</p>
              ) : generationPending ? (
                <>
                  <p>Preparing and checking your question…</p>
                  {!busy && (
                    <button className="secondary-button" onClick={() => void resumeGeneration()}>
                      Check question availability
                    </button>
                  )}
                </>
              ) : firstQuestionUnavailable ? (
                <>
                  <p>A new verified question is not available right now.</p>
                  <button className="primary-button" onClick={continuePractice}>
                    Try again
                  </button>
                </>
              ) : (
                <p>Preparing your question…</p>
              )}
            </div>
          ) : question && (
            <>
              <div className="practice-question-meta">
                <span>
                  Question {questionNumber}
                  {assessmentScope && ` of ${questionNumber + remainingObjectives.length}`}
                </span>
                <span className="practice-level">{presentation.difficulty}</span>
              </div>
              {assessmentScope && (
                <progress
                  className="practice-assessment-progress"
                  aria-label="Assessment progress"
                  value={completed ? questionNumber : questionNumber - 1}
                  max={questionNumber + remainingObjectives.length}
                />
              )}

              <div className="practice-prompt">
                <h3>{question.prompt}</h3>
                {question.instructions.map((instruction, index) => (
                  <p key={index}>{instruction}</p>
                ))}
              </div>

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

                    {question.choices.map((choice, choiceIndex) => (
                      <label
                        className="checkbox-label"
                        key={choice.choice_id}
                      >
                        <input
                          ref={choiceIndex === 0 ? answerInput : undefined}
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
                      ref={answerInput}
                      value={answer}
                      maxLength={256}
                      disabled={disabled}
                      onChange={(event) => setAnswer(event.target.value)}
                    />
                  </label>
                )}

                {!completed && (
                  <button
                    type="submit"
                    className="primary-button"
                    disabled={disabled || !answer.trim()}
                  >
                    Check answer
                  </button>
                )}
              </form>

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

                  {completed && attempt.assistance_status === 'assisted' && (
                    <p>Good work with the guidance. Try the next question on your own.</p>
                  )}
                  {attempt.grading_status === 'verified' && attempt.is_correct === false &&
                    (!tutor || tutor.status === 'active') && (
                      <div className="question-actions">
                        <button className="secondary-button" disabled={disabled} onClick={openTutor}>
                          {tutor ? 'Continue guided help' : 'Work through this with AI Tutor'}
                        </button>
                      </div>
                    )}
                </div>
              )}

              {pendingEvidence.length > 0 && (
                <div className="practice-feedback">
                  <strong>Updating your progress</strong>

                  <p>Your answers are saved. Retry the progress update to continue.</p>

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
                          <p>Progress could not be updated. Return to your curriculum and try again later.</p>
                        ) : (
                          <button
                            className="secondary-button"
                            disabled={busy || pending !== null}
                            onClick={() => void retryEvidence(item)}
                          >
                            Retry progress update
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </>
          )}

          {transition === 'complete' ? (
            <div className="practice-feedback correct" role="status">
              <strong>Assessment complete</strong>
              <p>You have completed the supported questions in this assessment.</p>
              <button className="primary-button" onClick={onBack}>Return to curriculum</button>
            </div>
          ) : transition === 'automatic' ? (
            <p role="status" className="progress-note">Moving to the next question…</p>
          ) : transition === 'resume' || transition === 'continue_learning' ? (
            <div className="question-actions">
              <button className="secondary-button" onClick={() => {
                if (transition === 'continue_learning') void advance('adaptive')
                else continuePractice()
              }}>
                {transition === 'continue_learning' ? 'Recommend next learning activity'
                  : recommendation?.decision.selected.action === 'study_resources' ||
                    recommendation?.execution_status === 'requires_learner_action'
                    ? 'Continue learning' : 'Retry loading question'}
              </button>
            </div>
          ) : null}

          {generationPending && presentation && (
            <div className="practice-feedback" role="status">
              <p>Preparing and checking your next question…</p>
              {!busy && (
                <button className="secondary-button" onClick={() => void resumeGeneration()}>
                  Check question availability
                </button>
              )}
            </div>
          )}

          {recommendation?.execution_status === 'unavailable' && presentation && (
            <p className="progress-note" role="status">
              {assessmentScope || remainingObjectives.length > 0
                ? "We couldn't prepare the next question. Try again."
                : "We couldn't prepare the next activity. Try again or choose another difficulty."}
            </p>
          )}

          {recommendation?.decision.selected.action === 'study_resources' &&
            recommendation.execution_status === 'completed' && (
              <p role="status">Review the suggested study resources before continuing.</p>
            )}
          {recommendation?.decision.selected.action === 'prerequisite_practice' &&
            recommendation.presentation && (
              <p className="progress-note">Let's practice a topic that will help with your understanding.</p>
            )}

          {busy && !generationPending && presentation && resourceStatus !== 'loading' && (
            <p role="status">
              {pending?.kind === 'attempt' ? 'Checking your answer…' : pending ? 'Preparing help…' : 'Preparing your next question…'}
            </p>
          )}

          {error && (!firstQuestionUnavailable || diagnostics) && (
            <p className="error-message" role="alert">
              {diagnostics ? error : 'Unable to complete the request. Please try again.'}
            </p>
          )}

          {pending && !busy && (
            <button className="secondary-button" onClick={() => void execute(pending)}>
              Retry request
            </button>
          )}
        </div>

        <aside className="practice-options" aria-label="Learning support">
          {!assessmentScope && (
            <section>
              <label className="practice-difficulty">
                Difficulty
                <select
                  value={difficulty}
                  disabled={activityDisabled || remainingObjectives.length > 0}
                  onChange={(event) => setDifficulty(
                    event.target.value as 'adaptive' | AssessmentItem['difficulty'],
                  )}
                >
                  <option value="adaptive">Adaptive (recommended)</option>
                  <option value="foundational">Foundational</option>
                  <option value="standard">Standard</option>
                  <option value="advanced">Advanced</option>
                </select>
              </label>
              <p className="progress-note">Applies to your next question.</p>
            </section>
          )}

          <div className="practice-support">
            <div className="practice-support-tabs" role="group" aria-label="Learning support">
              <button
                type="button"
                aria-pressed={sideTab === 'tutor'}
                onClick={() => {
                  setSideTab('tutor')
                  setTutorFocusRequest((value) => value + 1)
                }}
              >
                AI Tutor
              </button>
              <button
                type="button"
                aria-pressed={sideTab === 'resources'}
                onClick={() => setSideTab('resources')}
              >
                Study resources
              </button>
            </div>

            {sideTab === 'tutor' ? (
              <section className="practice-tutor-panel" aria-label="AI Tutor">
                {!tutor && assistance.length === 0 && (
                  <p>Work through the question with guidance when you need it.</p>
                )}

                {(tutor || assistance.length > 0) && (
                  <p className="progress-note">Guided answers are recorded as assisted. A fresh independent question checks your understanding.</p>
                )}

                {(tutor || assistance.length > 0) && (
                  <div ref={helpHistory} className="practice-help-history" aria-live="polite">
                    {tutor && (
                      <div className="tutor-conversation">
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
                    )}
                    {assistance.length > 0 && (
                      <div className="practice-hint-history">
                        {assistance.map((event) => (
                          <article
                            className="tutoring-event"
                            key={event.assistance_id}
                          >
                            <strong>
                              {event.content.reveals_solution ? 'Worked solution' : 'Hint'}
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
                  </div>
                )}

                {tutor && !completed && tutor.status === 'active' && (
                  <form
                    className="question-editor"
                    onSubmit={(event) => {
                      event.preventDefault()

                      replyToTutor(tutorResponse)
                    }}
                  >
                    <label>
                      Reply to your tutor
                      <input
                        ref={tutorReplyInput}
                        value={tutorResponse}
                        maxLength={256}
                        disabled={disabled}
                        onChange={(event) =>
                          setTutorResponse(event.target.value)
                        }
                        placeholder="Enter your response"
                      />
                    </label>

                    <div className="practice-help-actions">
                      <button type="button" className="secondary-button" disabled={disabled}
                        onClick={() => replyToTutor("I'm stuck")}>
                        I'm stuck
                      </button>
                      <button type="submit" className="primary-button" disabled={disabled || !tutorResponse.trim()}>
                        Send
                      </button>
                    </div>
                  </form>
                )}

                {tutor?.status === 'ready_for_answer' && !completed && (
                  <button className="primary-button" disabled={disabled} onClick={() => {
                    answerInput.current?.focus()
                    if (answerInput.current?.type !== 'radio') answerInput.current?.select()
                  }}>
                    Answer the original question
                  </button>
                )}

                {presentation && !completed && (
                  <div className="practice-help-actions">
                    {!tutor && (
                      <button
                        type="button"
                        className="primary-button"
                        disabled={disabled}
                        onClick={openTutor}
                      >
                        Ask AI Tutor
                      </button>
                    )}
                    {assistance.length < 4 && (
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
                )}
              </section>
            ) : (
              <section>
                <button
                  className="secondary-button"
                  disabled={activityDisabled}
                  onClick={() => void advance('study')}
                >
                  {resourceStatus === 'loading' ? 'Finding resources…' : 'Find study resources'}
                </button>
                {resourceStatus === 'error' && <p role="alert">Unable to load study resources. Try again.</p>}
                {resourceStatus === 'ready' && resources.length === 0 && (
                  <p>No study resources found for this skill.</p>
                )}
                {resources.length > 0 && (
                  <ul className="practice-resource-list">
                    {resources.map((resource) => (
                      <li key={resource.url}>
                        <a href={resource.url} target="_blank" rel="noopener noreferrer">
                          {resource.title}
                        </a>
                        <span>{resource.provider}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
          </div>
        </aside>
      </div>

      {diagnostics && recommendation && (
        <section className="practice-tutoring">
          <h3>Evaluation diagnostics</h3>
          <p>{recommendation.message}</p>
          {attempt && <p>Response: {attempt.assistance_status} · Evidence: {attempt.evidence_status}</p>}
          {recommendation.decision.prediction_used &&
            recommendation.observation.pace.probabilities && (
              <p>
                Estimated criterion attainment:
                {' '}{Math.round(recommendation.observation.pace.probabilities.within_3 * 100)}% within 3,
                {' '}{Math.round(recommendation.observation.pace.probabilities.within_5 * 100)}% within 5 eligible opportunities.
              </p>
          )}
          <details>
            <summary>Decision trace</summary>
            <p>Decision source: {recommendation.decision.decision_source}</p>
            <p>Model: {recommendation.decision.model ?? 'Not used'}</p>
            <p>Selected action: {recommendation.decision.selected.action}</p>
            <p>Selected difficulty: {recommendation.decision.selected.difficulty ?? 'Not applicable'}</p>
            {recommendation.fallback && (
              <p>
                Fallback: {recommendation.fallback.from_difficulty}
                {' → '}{recommendation.fallback.to_difficulty}
                {' (generation retries exhausted)'}
              </p>
            )}
            {recommendation.presentation && (
              <p>Delivered difficulty: {recommendation.presentation.difficulty}</p>
            )}
            <p>Prediction used: {String(recommendation.decision.prediction_used)}</p>
            <p>
              Prediction status: {recommendation.observation.pace.status}
              {recommendation.observation.pace.reason
                ? ` — ${recommendation.observation.pace.reason}`
                : ''}
            </p>
            <p>
              On-demand generation: {recommendation.generation_job_id ? 'Requested' : 'Not needed'}
            </p>
            <p>Execution: {recommendation.execution_status}</p>
          </details>
        </section>
      )}
    </section>
  )
}
