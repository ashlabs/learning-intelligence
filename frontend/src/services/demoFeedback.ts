export const FEEDBACK_PERSPECTIVES = ['student', 'teacher', 'parent', 'administrator'] as const
export type FeedbackPerspective = typeof FEEDBACK_PERSPECTIVES[number]

export const FEEDBACK_ISSUES = [
  'none', 'navigation', 'question_availability', 'response_time',
  'curriculum_or_assignment', 'access', 'other',
] as const
export type FeedbackIssue = typeof FEEDBACK_ISSUES[number]

export function buildDemoFeedback(
  perspective: FeedbackPerspective, ease: number, usefulness: number, issue: FeedbackIssue,
) {
  if (!FEEDBACK_PERSPECTIVES.includes(perspective) || !FEEDBACK_ISSUES.includes(issue) ||
    !Number.isInteger(ease) || ease < 1 || ease > 5 ||
    !Number.isInteger(usefulness) || usefulness < 1 || usefulness > 5) {
    throw new Error('Complete the feedback ratings and choose an issue.')
  }
  // Construct an allowlisted export. Do not include account, school,
  // learner, curriculum IDs, timestamps, device details or free text.
  return {
    schema_version: 1,
    perspective,
    ease_of_use: ease,
    perceived_usefulness: usefulness,
    issue,
  }
}
