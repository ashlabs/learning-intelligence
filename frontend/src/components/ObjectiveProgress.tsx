import { OBJECTIVE_PROGRESS_LABELS } from '../services/progressSummary'
import type {
  ObjectiveGoalProgress,
  ObjectiveGoalStatus,
  ObjectiveProgressSummary,
} from '../services/progressSummary'

const statuses = Object.keys(OBJECTIVE_PROGRESS_LABELS) as ObjectiveGoalStatus[]

export function ObjectiveProgressDistribution({
  summary,
  compact = false,
}: {
  summary: ObjectiveProgressSummary
  compact?: boolean
}) {
  if (summary.total === 0) {
    return <span className="progress-note">No learning objectives</span>
  }

  const visible = compact ? statuses.filter((status) => summary.counts[status] > 0) : statuses
  const description = statuses
    .map((status) => `${summary.counts[status]} ${OBJECTIVE_PROGRESS_LABELS[status]}`)
    .join(', ')

  // Inline spans allow the identical visual to appear inside a native details
  // summary, without introducing another interactive control in its header.
  return (
    <span className={`objective-distribution${compact ? ' objective-distribution-compact' : ''}`}>
      <span className="objective-distribution-header">
        <span>
          {summary.directObjectives > 0 ? (
            <>
              <strong>{summary.counts.reached}/{summary.directObjectives}</strong>
              {' directly mapped objectives with goals reached'}
            </>
          ) : 'No directly mapped objectives'}
        </span>
        <span>{summary.total} {summary.total === 1 ? 'objective' : 'objectives'} total</span>
      </span>
      <span className="objective-distribution-track" role="img"
        aria-label={`Distribution of ${summary.total} objectives: ${description}`}>
        {statuses.filter((status) => summary.counts[status] > 0).map((status) => (
          <span key={status} className={`objective-swatch-${status}`}
            style={{ width: `${summary.counts[status] / summary.total * 100}%` }}
            title={`${OBJECTIVE_PROGRESS_LABELS[status]}: ${summary.counts[status]}`} />
        ))}
      </span>
      <span className="objective-distribution-legend">
        {visible.map((status) => (
          <span className="objective-distribution-key" key={status}>
            <span className={`objective-swatch objective-swatch-${status}`} aria-hidden="true" />
            <span><strong>{summary.counts[status]}</strong> {OBJECTIVE_PROGRESS_LABELS[status]}</span>
          </span>
        ))}
      </span>
    </span>
  )
}

export function ObjectiveGoalBadge({ progress }: { progress: ObjectiveGoalProgress }) {
  return (
    <span className="objective-goal-badge">
      <span className={`objective-swatch objective-swatch-${progress.status}`} aria-hidden="true" />
      <span>{OBJECTIVE_PROGRESS_LABELS[progress.status]}</span>
      {progress.directGoals > 0 && (
        <span>· {progress.reachedDirectGoals}/{progress.directGoals} direct skill goals</span>
      )}
    </span>
  )
}
