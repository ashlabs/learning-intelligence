import { useEffect, useState } from 'react'
import { loadAssignedChecks } from '../services/assessment'
import type { AssignedCheck, PresentationScope } from '../services/assessment'
import { assignedCheckPlan } from '../services/assignedChecks'

export function AssignedCheckResults({ check }: { check: AssignedCheck }) {
  return (
    <>
      <p>{check.checked}/{check.targets.length} skills checked · {check.checked ? `${check.correct}/${check.checked} correct` : 'No verified responses'}
        {check.closed_at ? ' · Closed' : check.checked === check.targets.length ? ' · Completed' : ' · Open'}
        {!check.current_revision && ' · Earlier curriculum revision'}</p>
      <details>
        <summary>Results by skill</summary>
        <ul>
          {check.targets.map((target) => (
            <li key={target.skill_id}>{target.objective_title} · {target.skill_code} · {target.alignment === 'direct' ? 'Direct' : 'Related skill'} · {
              target.outcome === 'correct' ? 'Correct' : target.outcome === 'incorrect' ? 'Practice recommended' : 'Unassessed'
            }{target.evidence_pending && ' · Evidence synchronization pending'}</li>
          ))}
        </ul>
      </details>
    </>
  )
}

export function AssignedChecks({ scope, revision, onStart }: {
  scope: PresentationScope
  revision: number
  onStart: (check: AssignedCheck) => void
}) {
  const { learnerId, contextId, associationId } = scope
  const [checks, setChecks] = useState<AssignedCheck[] | null>(null)
  const [error, setError] = useState(false)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let cancelled = false
    loadAssignedChecks({ learnerId, contextId, associationId })
      .then((result) => { if (!cancelled) setChecks(result) })
      .catch(() => { if (!cancelled) setError(true) })
    return () => { cancelled = true }
  }, [learnerId, contextId, associationId, refresh])
  if (error) return <p role="status">Assigned skill checks unavailable. <button className="text-button" onClick={() => {
    setError(false)
    setRefresh((value) => value + 1)
  }}>Retry</button></p>
  if (!checks?.length) return null
  return (
    <section className="curriculum-panel">
      <h3>Teacher-assigned skill checks</h3>
      <p className="progress-note">The first verified independent standard diagnostic response for each assigned target counts, including ordinary diagnostic activity after assignment. Results are not mastery scores.</p>
      {checks.map((check) => (
        <div className="curriculum-goal" key={check.check_id}>
          <strong>{check.title}</strong>
          <AssignedCheckResults check={check} />
          {!check.closed_at && !check.current_revision && <p className="progress-note">Ask your teacher to assign a check for the current revision.</p>}
          {assignedCheckPlan(check, revision).targets.length > 0 &&
            <button className="primary-button" onClick={() => onStart(check)}>{check.checked ? 'Continue assigned check' : 'Start assigned check'}</button>}
        </div>
      ))}
    </section>
  )
}
