import { useEffect, useState } from 'react'
import { linkSchoolParent, loadSchoolParentAccess, revokeSchoolParent } from '../services/api'
import type { ClassLearner, ParentAccess } from '../services/api'
import { filterSchoolLearners, isAccountId } from '../services/schoolAdministration'

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request.'
}

function ParentRelationships({ schoolId, learner }: { schoolId: string; learner: ClassLearner }) {
  const learnerId = learner.learner_id
  const [access, setAccess] = useState<ParentAccess[] | null>(null)
  const [parentId, setParentId] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    loadSchoolParentAccess(schoolId, learnerId)
      .then((result) => {
        if (result.some((item) => item.learner_id !== learnerId || item.role !== 'parent')) {
          throw new Error('Parent access scope mismatch.')
        }
        if (!cancelled) setAccess(result)
      })
      .catch((failure: unknown) => { if (!cancelled) setError(errorMessage(failure)) })
    return () => { cancelled = true }
  }, [schoolId, learnerId, refresh])

  function reload() {
    setAccess(null)
    setError('')
    setRefresh((value) => value + 1)
  }

  async function link() {
    if (busy || access === null || !parentId.trim()) return
    if (!isAccountId(parentId)) { setError('Enter the full parent account ID.'); return }
    if (!window.confirm(`Confirm that this account belongs to an authorized parent or guardian of ${learner.display_name}. This grants access to the learner’s profile and learning records.`)) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await linkSchoolParent(schoolId, learnerId, parentId.trim())
      setParentId('')
      setNotice('Parent access linked. The parent can refresh their application to view the learner.')
      reload()
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  async function revoke(item: ParentAccess) {
    if (busy || access === null || !window.confirm(`Revoke this parent’s access to ${learner.display_name}? Learner history and other account roles will be preserved.`)) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await revokeSchoolParent(schoolId, learnerId, item.account_id)
      setNotice('Parent access revoked.')
      reload()
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert" className="error-message">{error}</p>}
      {access === null ? error
        ? <button className="secondary-button" onClick={reload}>Retry</button>
        : <p role="status">Loading parent relationships…</p>
      : (
        <>
          <h4>Active parent accounts ({access.filter((item) => item.status === 'active').length})</h4>
          {!access.some((item) => item.status === 'active') ? <p>No active parent accounts linked.</p> : (
            <ul className="admin-directory-list">
              {access.filter((item) => item.status === 'active').map((item) => (
                <li key={item.learner_access_id}>
                  <code className="admin-account-id">{item.account_id}</code>
                  <button className="secondary-button admin-revoke" disabled={busy}
                    onClick={() => void revoke(item)}>Revoke access</button>
                </li>
              ))}
            </ul>
          )}
          {access.some((item) => item.status === 'revoked') && <details className="admin-revoked-access">
            <summary>Revoked parent accounts ({access.filter((item) => item.status === 'revoked').length})</summary>
            <ul className="admin-directory-list">{access.filter((item) => item.status === 'revoked').map((item) =>
              <li key={item.learner_access_id}><code className="admin-account-id">{item.account_id}</code><span>Revoked</span></li>)}</ul>
          </details>}
          <h4>Link a parent account</h4>
          <form className="admin-inline-form" onSubmit={(event) => { event.preventDefault(); void link() }}>
            <label className="school-field">Parent account ID
              <input required value={parentId} disabled={busy} onChange={(event) => setParentId(event.target.value)} />
            </label>
            <button className="primary-button" type="submit" disabled={busy || !parentId.trim()}>Link parent</button>
          </form>
        </>
      )}
    </>
  )
}

export function ParentAccessManagement({ schoolId, roster, initialLearnerId, onLearnerChange }: {
  schoolId: string
  roster: ClassLearner[]
  initialLearnerId?: string | null
  onLearnerChange?: (learnerId: string) => void
}) {
  const [learnerId, setLearnerId] = useState(initialLearnerId ?? '')
  const selected = roster.find((learner) => learner.learner_id === learnerId)

  return (
    <section className="admin-management-section">
      <h3>Parent access</h3>
      <p>Use the account ID of an initialized and verified parent or guardian.
        A parent link grants access to the learner’s records across their contexts.</p>
      {roster.length ? <label className="school-field admin-learner-picker">Learner
        <select value={selected?.learner_id ?? ''} onChange={(event) => { setLearnerId(event.target.value); onLearnerChange?.(event.target.value) }}>
          <option value="">Choose a learner</option>
          {filterSchoolLearners(roster, '').map((learner) => (
            <option key={learner.learner_id} value={learner.learner_id}>{learner.display_name} · {learner.learner_id.slice(0, 8)}</option>
          ))}
        </select>
      </label> : <p>No learners on this school’s roster.</p>}
      {learnerId && !selected && <p role="alert" className="error-message">This learner is not in the school roster.</p>}
      {selected && <div className="admin-list-section">
        <h3>{selected.display_name}</h3>
        <ParentRelationships key={`${schoolId}:${selected.learner_id}`} schoolId={schoolId} learner={selected} />
      </div>}
    </section>
  )
}
