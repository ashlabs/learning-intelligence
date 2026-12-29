export type QuestionTransition = 'none' | 'complete' | 'automatic' | 'resume' | 'continue_learning'

export function questionTransition({
  blocked,
  hasPresentation,
  verified,
  correct,
  scopeAssessment,
  remainingObjectives,
  requested,
}: {
  blocked: boolean
  hasPresentation: boolean
  verified: boolean
  correct: boolean
  scopeAssessment: boolean
  remainingObjectives: number
  requested: boolean
}): QuestionTransition {
  if (blocked || !hasPresentation || !verified) return 'none'
  if (correct) {
    if (scopeAssessment && remainingObjectives === 0) return 'complete'
    return requested ? 'resume' : 'automatic'
  }

  // Incorrect guided-practice responses can be retried or lead to support.
  // Scope reassessment retains its existing correct-response completion rule.
  return !scopeAssessment && remainingObjectives === 0 ? 'continue_learning' : 'none'
}
