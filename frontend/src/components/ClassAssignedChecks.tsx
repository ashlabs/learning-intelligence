import { useEffect, useState } from 'react'
import type { ClassAssignmentScope } from '../services/api'
import { assignSchoolCheck, closeSchoolCheck, loadSchoolChecks } from '../services/assessment'
import type { AssignedCheck, PresentationScope } from '../services/assessment'
import { AssignedCheckResults } from './AssignedChecks'
import { AssignedCheckComparison } from './AssignedCheckComparison'
import { teacherCheckSummary } from '../services/teacherOverview'

export interface ClassCheckRecipient extends PresentationScope {
  displayName: string
  revision: number
}

type Entry = { recipient: ClassCheckRecipient; checks: AssignedCheck[] | null }

export function ClassAssignedChecks({ scope, recipients, compact = false }: {
  scope: ClassAssignmentScope
  recipients: ClassCheckRecipient[]
  compact?: boolean
}) {
  const { schoolId, classId, role } = scope
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [title, setTitle] = useState('Assigned skill check')
  const [selection, setSelection] = useState('all')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let cancelled = false
    async function load() {
      const result: Entry[] = []
      for (let offset = 0; offset < recipients.length; offset += 4) {
        const batch = recipients.slice(offset, offset + 4)
        result.push(...await Promise.all(batch.map(async (recipient) => {
          try {
            return { recipient, checks: await loadSchoolChecks({ schoolId, classId, role }, recipient) }
          } catch {
            return { recipient, checks: null }
          }
        })))
        if (cancelled) return
      }
      if (!cancelled) setEntries(result)
    }
    void load()
    return () => { cancelled = true }
  }, [schoolId, classId, role, recipients, refresh])

  const eligible = (entries ?? []).filter((entry) => entry.checks !== null &&
    !entry.checks.some((check) => !check.closed_at))
  const selected = eligible.filter((entry) => selection === 'all' || entry.recipient.learnerId === selection)
  const summary = teacherCheckSummary(entries ?? [])
  const rows = compact ? [...(entries ?? [])].sort((a, b) =>
    Number(Boolean(b.checks?.some((check) => !check.closed_at))) - Number(Boolean(a.checks?.some((check) => !check.closed_at))) ||
    a.recipient.displayName.localeCompare(b.recipient.displayName)) : entries ?? []

  function reload() {
    setEntries(null)
    setRefresh((value) => value + 1)
  }

  async function assign() {
    if (busy || !title.trim() || !selected.length) return
    setBusy(true)
    setNotice('')
    let succeeded = 0
    for (const { recipient } of selected) {
      try {
        await assignSchoolCheck(scope, recipient, title.trim(), recipient.revision)
        succeeded += 1
      } catch {
        // Report partial completion; never assume that every request succeeded.
      }
    }
    setNotice(`Assigned to ${succeeded}/${selected.length} learners.${succeeded !== selected.length ? ' Refresh results before retrying unsuccessful assignments.' : ''}`)
    setSelection('all')
    setBusy(false)
    reload()
  }

  async function close(recipient: ClassCheckRecipient, checkId: string) {
    if (busy || !window.confirm('Close this skill check? Responses submitted later will not count.')) return
    setBusy(true)
    setNotice('')
    try {
      await closeSchoolCheck(scope, recipient, checkId)
      setNotice('Skill check closed.')
    } catch {
      setNotice('Unable to close the check. Refresh results and try again.')
    } finally {
      setBusy(false)
      reload()
    }
  }

  return (
    <section className={compact ? "teacher-checks-workspace" : "curriculum-panel"}>
      <div className="learner-progress-heading">
        <h3>Assigned skill checks</h3>
        <button className="secondary-button" disabled={busy || entries === null} onClick={reload}>Refresh results</button>
      </div>
      <p className="progress-note">Assign one formative check per learner for the selected curriculum revision. The first verified independent standard diagnostic response after assignment counts for each supported target; closing stops further responses from counting.</p>
      {notice && <p role="status">{notice}</p>}
      {entries === null ? <p role="status">Loading checks…</p> : (
        <>
          {compact && <section className="teacher-metric-strip teacher-check-metrics" aria-label="Current open checks">
            <div><span>Open current-revision checks</span><strong>{entries.length && summary.unavailable === entries.length ? '—' : summary.open}</strong></div>
            <div><span>Verified targets checked (open)</span><strong>{summary.targets ? `${summary.checked}/${summary.targets}` : '—'}</strong></div>
            <div><span>Eligible learners for assignment</span><strong>{entries.length && summary.unavailable === entries.length ? '—' : eligible.length}</strong></div>
          </section>}
          {compact && summary.unavailable > 0 && <p className="teacher-coverage-note" role="status">{summary.unavailable} learner result records unavailable. Counts reflect available data.</p>}
          {eligible.length > 0 && (
            <form className={compact ? 'teacher-check-assignment' : undefined} onSubmit={(event) => { event.preventDefault(); void assign() }}>
              <label className="school-field">Check title
                <input required maxLength={120} value={title} disabled={busy} onChange={(event) => setTitle(event.target.value)} />
              </label>
              <label className="school-field">Assign to
                <select value={selection} disabled={busy} onChange={(event) => setSelection(event.target.value)}>
                  <option value="all">All eligible learners ({eligible.length})</option>
                  {eligible.map(({ recipient }) => <option key={recipient.learnerId} value={recipient.learnerId}>{recipient.displayName}</option>)}
                </select>
              </label>
              <button className="primary-button" disabled={busy || !selected.length || !title.trim()} type="submit">Assign skill check</button>
            </form>
          )}
          {!eligible.length && <p>{summary.unavailable ? 'No eligible learners in the available records.' : 'No eligible learners without an open check.'}</p>}
          {compact && <h4 className="teacher-results-heading">Results by learner</h4>}
          {rows.map(({ recipient, checks }) => (
            <div className={compact ? "teacher-check-result" : "curriculum-goal"} key={recipient.learnerId}>
              <h4>{recipient.displayName}</h4>
              {checks === null ? <p>Results unavailable.</p> : !checks.length ? <p>No assigned checks.</p> : compact ? <>
                {checks.filter((check) => !check.closed_at).map((check) => (
                  <div key={check.check_id} className="teacher-check-detail">
                    <strong>{check.title}</strong>
                    <AssignedCheckResults check={check} />
                    <button className="secondary-button" disabled={busy} onClick={() => void close(recipient, check.check_id)}>Close check</button>
                  </div>
                ))}
                {checks.some((check) => check.closed_at) && <details className="teacher-closed-checks">
                  <summary>Closed checks ({checks.filter((check) => check.closed_at).length})</summary>
                  {checks.filter((check) => check.closed_at).map((check) => <div key={check.check_id} className="teacher-check-detail">
                    <strong>{check.title}</strong><AssignedCheckResults check={check} />
                  </div>)}
                </details>}
              </> : checks.map((check) => (
                <div key={check.check_id}>
                  <strong>{check.title}</strong>
                  <AssignedCheckResults check={check} />
                  {!check.closed_at && <button className="secondary-button" disabled={busy}
                    onClick={() => void close(recipient, check.check_id)}>Close check</button>}
                </div>
              ))}
              {checks && checks.length > 0 && <AssignedCheckComparison checks={checks} />}
            </div>
          ))}
        </>
      )}
    </section>
  )
}
