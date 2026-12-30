import { useState } from 'react'
import type { AssignedCheck } from '../services/assessment'
import { comparableCheckPairs } from '../services/checkComparison'
import type { PairedResults } from '../services/checkComparison'

function dateLabel(check: AssignedCheck) {
  return new Date(check.assigned_at).toLocaleDateString()
}

function ResultGroup({ label, results }: { label: string; results: PairedResults }) {
  if (!results.count) return <p>{label}: No paired verified responses.</p>
  return (
    <div className="curriculum-goal">
      <strong>{label}</strong>
      <div className="learner-progress-heading">
        <span>Baseline correct</span><span>{results.baselineCorrect}/{results.count}</span>
      </div>
      <progress aria-label={`${label} baseline correct`} value={results.baselineCorrect} max={results.count} />
      <div className="learner-progress-heading">
        <span>Follow-up correct</span><span>{results.followupCorrect}/{results.count}</span>
      </div>
      <progress aria-label={`${label} follow-up correct`} value={results.followupCorrect} max={results.count} />
      <p className="progress-note">{results.improved} changed from incorrect to correct · {results.declined} changed from correct to incorrect</p>
    </div>
  )
}

export function AssignedCheckComparison({ checks }: { checks: AssignedCheck[] }) {
  const [selection, setSelection] = useState('')
  const pairs = comparableCheckPairs(checks)
  const pair = pairs.find((item) => item.key === selection) ?? pairs[0]

  return (
    <details className="school-management-details">
      <summary>Compare formative checks</summary>
      {!pair ? <p>Close two non-overlapping checks for the same curriculum revision to compare results.</p> : (
        <>
          <label className="school-field">Baseline → Follow-up
            <select value={pair.key} onChange={(event) => setSelection(event.target.value)}>
              {pairs.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.baseline.title} ({dateLabel(item.baseline)}) → {item.followup.title} ({dateLabel(item.followup)})
                  {' · Rev '}{item.baseline.curriculum_revision}
                </option>
              ))}
            </select>
          </label>
          <p>Matched verified responses: {pair.results.matched}/{pair.results.baselineTargets} baseline targets · {pair.results.matched}/{pair.results.followupTargets} follow-up targets</p>
          <ResultGroup label="Direct skills" results={pair.results.direct} />
          <ResultGroup label="Related skills" results={pair.results.related} />
          <p className="progress-note">
            Only identical objective, skill and alignment pairs with verified independent responses and no pending evidence synchronization count.
            Unassessed or pending responses are excluded, not scored as incorrect.
            This descriptive comparison does not establish mastery or a causal learning effect.
          </p>
        </>
      )}
    </details>
  )
}
