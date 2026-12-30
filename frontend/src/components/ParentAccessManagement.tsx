import { useEffect, useState } from 'react'
import { linkSchoolParent, loadSchoolParentAccess, revokeSchoolParent } from '../services/api'
import type { ClassLearner, ParentAccess } from '../services/api'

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
          {access.length === 0 ? <p>No parent accounts linked.</p> : (
            <ul className="learner-list">
              {access.map((item) => (
                <li className="learner-row school-access-row" key={item.learner_access_id}>
                  <span className="learner-details">
                    <span className="row-title">{item.status === 'active' ? 'Active parent access' : 'Revoked parent access'}</span>
                    <span className="row-subtitle">{item.account_id}</span>
                  </span>
                  {item.status === 'active' && <button className="secondary-button" disabled={busy}
                    onClick={() => void revoke(item)}>Revoke</button>}
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={(event) => { event.preventDefault(); void link() }}>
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

export function ParentAccessManagement({ schoolId, roster }: { schoolId: string; roster: ClassLearner[] }) {
  const [learnerId, setLearnerId] = useState('')
  const selected = roster.find((learner) => learner.learner_id === learnerId)

  return (
    <details className="school-management-details">
      <summary>Manage parent access</summary>
      <p>Use the account ID of an initialized and verified parent or guardian.
        A parent link grants access to the learner’s records across their contexts.</p>
      <label className="school-field">Learner
        <select value={selected?.learner_id ?? ''} onChange={(event) => setLearnerId(event.target.value)}>
          <option value="">Choose a learner</option>
          {roster.map((learner) => (
            <option key={learner.learner_id} value={learner.learner_id}>{learner.display_name}</option>
          ))}
        </select>
      </label>
      {selected && <ParentRelationships key={`${schoolId}:${selected.learner_id}`} schoolId={schoolId} learner={selected} />}
    </details>
  )
}
