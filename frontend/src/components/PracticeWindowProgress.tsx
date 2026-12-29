import type { PracticeWindow } from '../services/learningPlan'
import type { PracticeWindowSnapshot } from '../hooks/usePracticeWindowProgress'

export function PracticeWindowProgress({
  window,
  current,
  blocked,
  onReview,
}: {
  window: PracticeWindow
  current: PracticeWindowSnapshot | null
  blocked: boolean
  onReview: () => void
}) {
  return (
    <section className="practice-window" aria-label="Planned practice window">
      <div className="learner-progress-heading">
        <strong>Practice target · {window.target.skillCode}</strong>
        <span>{window.opportunities} eligible opportunities before review</span>
      </div>
      {!current ? (
        <p role="status" className="progress-note">Updating eligible practice progress…</p>
      ) : 'error' in current ? (
        <div>
          <p className="progress-note" role="status">{current.error} Return to the plan to refresh.</p>
          <button className="secondary-button" disabled={blocked} onClick={onReview}>Review learning plan</button>
        </div>
      ) : (
        <>
          <progress
            aria-label="Completed eligible practice opportunities"
            value={Math.min(current.progress.completed, window.opportunities)}
            max={window.opportunities}
          />
          <p role="status" className="progress-note">
            {current.progress.completed} new eligible opportunities recorded for the planned skill.
          </p>
          {current.progress.reviewReady && (
            <div className="practice-window-review">
              <strong className="criterion-attained">
                {current.progress.attained ? 'Practice goal reached' : 'Ready to review your learning plan'}
              </strong>
              <button className="secondary-button" disabled={blocked} onClick={onReview}>
                Review updated plan
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
