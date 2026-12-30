import { useState } from 'react'
import {
  createEnrolledLearner, enrollSchoolLearner, grantSchoolTeacher, revokeSchoolTeacher,
} from '../services/api'
import type { ClassLearner, SchoolStaff } from '../services/api'
import { availableSchoolLearners, isAccountId } from '../services/schoolAdministration'

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

export function TeacherAccessManagement({ schoolId, teachers, onChange }: {
  schoolId: string
  teachers: SchoolStaff[]
  onChange: (notice?: string) => void
}) {
  const [accountId, setAccountId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const visible = teachers.filter((teacher) => teacher.account_id.toLowerCase().includes(search.trim().toLowerCase()))
    .sort((a, b) => a.account_id.localeCompare(b.account_id))

  async function grant() {
    if (busy || !accountId.trim()) return
    if (!isAccountId(accountId)) { setError('Enter the full teacher account ID.'); return }
    setBusy(true)
    setError('')
    try {
      await grantSchoolTeacher(schoolId, accountId.trim())
      setAccountId('')
      onChange('Teacher access granted.')
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  async function revoke(teacher: SchoolStaff) {
    if (busy || !window.confirm(`Revoke school access and class assignments for teacher account ${teacher.account_id}?`)) return
    setBusy(true)
    setError('')
    try {
      await revokeSchoolTeacher(schoolId, teacher.account_id)
      onChange('Teacher access revoked.')
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return <section className="admin-management-section">
    <h3>Grant teacher access</h3>
    <p>The teacher must first sign in and share their account ID with you.</p>
    <form className="admin-inline-form" onSubmit={(event) => { event.preventDefault(); void grant() }}>
      <label className="school-field">Teacher account ID
        <input value={accountId} onChange={(event) => setAccountId(event.target.value)} disabled={busy} required />
      </label>
      <button className="primary-button" type="submit" disabled={busy || !accountId.trim()}>
        {busy ? 'Working…' : 'Grant access'}
      </button>
    </form>
    {error && <p className="error-message" role="alert">{error}</p>}
    <section className="admin-list-section">
      <div className="admin-section-heading">
        <h3>Active teacher accounts ({teachers.length})</h3>
        <input type="search" aria-label="Find teacher account" placeholder="Find account ID" value={search} onChange={(event) => setSearch(event.target.value)} />
      </div>
      {!teachers.length ? <p>No active teacher accounts.</p> : !visible.length ? <p>No matching accounts.</p> :
        <ul className="admin-directory-list">
          {visible.map((teacher) => <li key={teacher.membership_id}>
            <code className="admin-account-id">{teacher.account_id}</code>
            <button className="secondary-button admin-revoke" disabled={busy} onClick={() => void revoke(teacher)}>Revoke access</button>
          </li>)}
        </ul>}
    </section>
  </section>
}

export function LearnerEnrollmentManagement({ schoolId, classId, roster, schoolLearners, onChange }: {
  schoolId: string
  classId: string
  roster: ClassLearner[]
  schoolLearners: ClassLearner[] | null
  onChange: (notice?: string) => void
}) {
  const [mode, setMode] = useState<'existing' | 'new'>('existing')
  const [displayName, setDisplayName] = useState('')
  const [studentId, setStudentId] = useState('')
  const [parentId, setParentId] = useState('')
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')
  const [selectedLearner, setSelectedLearner] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const available = availableSchoolLearners(schoolLearners ?? [], roster)
  const chosen = available.find((learner) => learner.learner_id === selectedLearner)

  async function onboard() {
    if (busy || !displayName.trim() || !studentId.trim() || !timezone.trim()) return
    if (!isAccountId(studentId) || (parentId.trim() && !isAccountId(parentId))) {
      setActionError('Enter the full student account ID and, if supplied, full parent account ID.')
      return
    }
    if (parentId.trim() && !window.confirm(`Confirm that the supplied parent account belongs to an authorized parent or guardian of ${displayName.trim()}. Parent access includes the learner’s records across their contexts.`)) return
    setBusy(true)
    setActionError('')
    try {
      await createEnrolledLearner(schoolId, classId, {
        display_name: displayName.trim(), student_account_id: studentId.trim(),
        parent_account_id: parentId.trim() || null, timezone: timezone.trim(), preferred_language: 'en',
      })
      onChange('Learner created and enrolled.')
    } catch (reason: unknown) {
      setActionError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  async function enroll() {
    if (busy || !chosen) return
    setBusy(true)
    setActionError('')
    try {
      await enrollSchoolLearner(schoolId, classId, chosen.learner_id)
      onChange(`${chosen.display_name} enrolled in this class.`)
    } catch (reason: unknown) {
      setActionError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return <section className="admin-management-section">
    <h3>Enroll learners</h3>
    <div className="admin-mode-buttons" role="group" aria-label="Enrollment method">
      <button type="button" className="secondary-button" disabled={busy} aria-pressed={mode === 'existing'}
        onClick={() => { setMode('existing'); setActionError('') }}>Existing school learner</button>
      <button type="button" className="secondary-button" disabled={busy} aria-pressed={mode === 'new'}
        onClick={() => { setMode('new'); setActionError('') }}>New learner</button>
    </div>
    {mode === 'existing' ? <>
      {!schoolLearners ? <p role="status">The school learner directory is unavailable. Refresh school data to retry.</p>
        : available.length === 0 ? <p>No other learners on this school’s roster are available.</p> :
          <form className="admin-inline-form" onSubmit={(event) => { event.preventDefault(); void enroll() }}>
            <label className="school-field">Learner
              <select value={chosen?.learner_id ?? ''} disabled={busy} onChange={(event) => setSelectedLearner(event.target.value)}>
                <option value="">Choose a learner</option>
                {available.map((learner) => <option key={learner.learner_id} value={learner.learner_id}>
                  {learner.display_name} · {learner.learner_id.slice(0, 8)}
                </option>)}
              </select>
            </label>
            <button className="primary-button" type="submit" disabled={busy || !chosen}>Enroll learner</button>
          </form>}
    </> : <>
      <p>The student must first sign in and share their account ID. Parent linking can be completed here or later under Parent access.</p>
      <form className="admin-enrollment-form" onSubmit={(event) => { event.preventDefault(); void onboard() }}>
        <label className="school-field">Learner display name
          <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} maxLength={120} disabled={busy} required />
        </label>
        <label className="school-field">Timezone
          <input value={timezone} onChange={(event) => setTimezone(event.target.value)} disabled={busy} required />
        </label>
        <label className="school-field">Student account ID
          <input value={studentId} onChange={(event) => setStudentId(event.target.value)} disabled={busy} required />
        </label>
        <label className="school-field">Parent account ID (optional)
          <input value={parentId} onChange={(event) => setParentId(event.target.value)} disabled={busy} />
        </label>
        <div>
          <button className="primary-button" type="submit" disabled={busy || !displayName.trim() || !studentId.trim() || !timezone.trim()}>
            {busy ? 'Creating…' : 'Create and enroll learner'}
          </button>
        </div>
      </form>
    </>}
    {actionError && <p className="error-message" role="alert">{actionError}</p>}
  </section>
}
