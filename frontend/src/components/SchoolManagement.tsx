import { useEffect, useState } from 'react'
import {
  createEnrolledLearner,
  enrollSchoolLearner,
  grantSchoolTeacher,
  loadSchoolLearners,
  revokeSchoolTeacher,
} from '../services/api'
import type { ClassLearner, SchoolStaff } from '../services/api'
import { ParentAccessManagement } from './ParentAccessManagement'

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

export function TeacherAccessManagement({
  schoolId,
  teachers,
  onChange,
}: {
  schoolId: string
  teachers: SchoolStaff[]
  onChange: () => void
}) {
  const [accountId, setAccountId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function grant() {
    if (busy || !accountId.trim()) return
    setBusy(true)
    setError('')
    try {
      await grantSchoolTeacher(schoolId, accountId.trim())
      setAccountId('')
      onChange()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  async function revoke(teacher: SchoolStaff) {
    if (busy || !window.confirm('Revoke this teacher’s school access and class assignments?')) return
    setBusy(true)
    setError('')
    try {
      await revokeSchoolTeacher(schoolId, teacher.account_id)
      onChange()
    } catch (reason: unknown) {
      setError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="curriculum-panel school-management-panel">
      <h3>Teacher access</h3>
      <p>The teacher must first sign in and share their account ID with you.</p>
      <form onSubmit={(event) => { event.preventDefault(); void grant() }}>
        <label className="school-field">
          Teacher account ID
          <input value={accountId} onChange={(event) => setAccountId(event.target.value)} required />
        </label>
        <button className="primary-button" type="submit" disabled={busy || !accountId.trim()}>
          Grant teacher access
        </button>
      </form>

      {teachers.length > 0 && (
        <ul className="learner-list">
          {teachers.map((teacher) => (
            <li className="learner-row school-access-row" key={teacher.membership_id}>
              <span className="learner-details">
                <span className="row-title">Teacher</span>
                <span className="row-subtitle">{teacher.account_id}</span>
              </span>
              <button className="secondary-button" disabled={busy} onClick={() => void revoke(teacher)}>
                Revoke
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="error-message" role="alert">{error}</p>}
    </article>
  )
}

export function LearnerEnrollmentManagement({
  schoolId,
  classId,
  roster,
  onChange,
}: {
  schoolId: string
  classId: string
  roster: ClassLearner[]
  onChange: () => void
}) {
  const [displayName, setDisplayName] = useState('')
  const [studentId, setStudentId] = useState('')
  const [parentId, setParentId] = useState('')
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')
  const [schoolLearners, setSchoolLearners] = useState<ClassLearner[] | null>(null)
  const [selectedLearner, setSelectedLearner] = useState('')
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    loadSchoolLearners(schoolId)
      .then((learners) => { if (!cancelled) setSchoolLearners(learners) })
      .catch((reason: unknown) => { if (!cancelled) setLoadError(errorMessage(reason)) })
    return () => { cancelled = true }
  }, [schoolId])

  const available = schoolLearners?.filter(
    (learner) => !roster.some((member) => member.learner_id === learner.learner_id),
  ) ?? []

  async function onboard() {
    if (busy || !displayName.trim() || !studentId.trim() || !timezone.trim()) return
    setBusy(true)
    setActionError('')
    try {
      await createEnrolledLearner(schoolId, classId, {
        display_name: displayName.trim(),
        student_account_id: studentId.trim(),
        parent_account_id: parentId.trim() || null,
        timezone: timezone.trim(),
        preferred_language: 'en',
      })
      onChange()
    } catch (reason: unknown) {
      setActionError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  async function enroll() {
    if (busy || !selectedLearner) return
    setBusy(true)
    setActionError('')
    try {
      await enrollSchoolLearner(schoolId, classId, selectedLearner)
      onChange()
    } catch (reason: unknown) {
      setActionError(errorMessage(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="curriculum-panel school-management-panel">
      <h3>Student enrollment</h3>

      <details className="school-management-details">
        <summary>Enroll an existing school learner</summary>
        {loadError && <p role="alert" className="error-message">{loadError}</p>}
        {schoolLearners === null && !loadError && <p role="status">Loading school roster…</p>}
        {schoolLearners !== null && available.length === 0 && (
          <p>No other learners on this school’s roster are available.</p>
        )}
        {available.length > 0 && (
          <form onSubmit={(event) => { event.preventDefault(); void enroll() }}>
            <label className="school-field">
              Learner
              <select value={selectedLearner} onChange={(event) => setSelectedLearner(event.target.value)}>
                <option value="">Choose a learner</option>
                {available.map((learner) => (
                  <option key={learner.learner_id} value={learner.learner_id}>
                    {learner.display_name} · {learner.learner_id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
            <button className="primary-button" type="submit" disabled={busy || !selectedLearner}>
              Enroll learner
            </button>
          </form>
        )}
      </details>

      <details className="school-management-details">
        <summary>Onboard a new learner</summary>
        <p>Use initialized student and optional parent account IDs provided by the account holders.</p>
        <form onSubmit={(event) => { event.preventDefault(); void onboard() }}>
          <label className="school-field">
            Learner display name
            <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} maxLength={120} required />
          </label>
          <label className="school-field">
            Student account ID
            <input value={studentId} onChange={(event) => setStudentId(event.target.value)} required />
          </label>
          <label className="school-field">
            Parent account ID (optional)
            <input value={parentId} onChange={(event) => setParentId(event.target.value)} />
          </label>
          <label className="school-field">
            Timezone
            <input value={timezone} onChange={(event) => setTimezone(event.target.value)} required />
          </label>
          <button className="primary-button" type="submit" disabled={busy || !displayName.trim() || !studentId.trim() || !timezone.trim()}>
            Create and enroll learner
          </button>
        </form>
      </details>
      <ParentAccessManagement schoolId={schoolId} roster={roster} />
      {actionError && <p className="error-message" role="alert">{actionError}</p>}
    </article>
  )
}
