import { useEffect, useState } from 'react'
import {
  assignClassTeacher,
  createSchoolClass,
  loadClassRoster,
  loadSchoolClasses,
  loadSchoolStaff,
  removeClassEnrollment,
} from '../services/api'
import type { ClassLearner, SchoolClass, SchoolStaff, StaffPersona } from '../services/api'
import { ClassCurriculumAssignments } from './ClassCurriculumAssignments'
import { ClassProgressDashboard } from './ClassProgressDashboard'
import { LearnerEnrollmentManagement, TeacherAccessManagement } from './SchoolManagement'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; message: string }

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

function ClassRoster({
  persona,
  schoolClass,
  teachers,
  onBack,
}: {
  persona: StaffPersona
  schoolClass: SchoolClass
  teachers: SchoolStaff[]
  onBack: () => void
}) {
  const [state, setState] = useState<LoadState<ClassLearner[]>>({ status: 'loading' })
  const [selectedTeacher, setSelectedTeacher] = useState('')
  const [assignmentMessage, setAssignmentMessage] = useState('')
  const [assignmentError, setAssignmentError] = useState('')
  const [busy, setBusy] = useState(false)
  const [rosterError, setRosterError] = useState('')
  const [rosterRevision, setRosterRevision] = useState(0)

  useEffect(() => {
    let cancelled = false
    loadClassRoster(persona.school_id, schoolClass.class_id, persona.role)
      .then((data) => {
        if (!cancelled) setState({ status: 'ready', data })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'error', message: errorMessage(error) })
      })
    return () => { cancelled = true }
  }, [persona.school_id, persona.role, schoolClass.class_id, rosterRevision])

  async function assignTeacher() {
    if (!selectedTeacher || busy) return

    setBusy(true)
    setAssignmentMessage('')
    setAssignmentError('')
    try {
      await assignClassTeacher(persona.school_id, schoolClass.class_id, selectedTeacher)
      setAssignmentMessage('Teacher assigned to this class.')
      setSelectedTeacher('')
    } catch (error: unknown) {
      setAssignmentError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  function refreshRoster() {
    setRosterError('')
    setState({ status: 'loading' })
    setRosterRevision((value) => value + 1)
  }

  async function removeLearner(learner: ClassLearner) {
    if (busy || !window.confirm('Remove this class enrollment? Learning records will be preserved.')) return
    setBusy(true)
    setRosterError('')
    try {
      await removeClassEnrollment(persona.school_id, schoolClass.class_id, learner.learner_id)
      refreshRoster()
    } catch (error: unknown) {
      setRosterError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-section">
      <button className="text-button" onClick={onBack}>← Classes</button>
      <h2>{schoolClass.display_name}</h2>

      {persona.role === 'administrator' && (
        <article className="curriculum-panel school-management-panel">
          <h3>Assign a teacher</h3>
          {teachers.length === 0 ? <p>No active teacher memberships in this school.</p> : (
            <form onSubmit={(event) => { event.preventDefault(); void assignTeacher() }}>
              <label className="school-field">
                Teacher account
                <select value={selectedTeacher} onChange={(event) => setSelectedTeacher(event.target.value)}>
                  <option value="">Choose a teacher</option>
                  {teachers.map((teacher) => (
                    <option key={teacher.membership_id} value={teacher.membership_id}>
                      Teacher · {teacher.account_id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </label>
              <button className="primary-button" type="submit" disabled={busy || !selectedTeacher}>
                {busy ? 'Assigning…' : 'Assign teacher'}
              </button>
            </form>
          )}
          {assignmentMessage && <p role="status">{assignmentMessage}</p>}
          {assignmentError && <p role="alert" className="error-message">{assignmentError}</p>}
        </article>
      )}

      {persona.role === 'administrator' && state.status === 'ready' && (
        <LearnerEnrollmentManagement
          schoolId={persona.school_id}
          classId={schoolClass.class_id}
          roster={state.data}
          onChange={refreshRoster}
        />
      )}

      {state.status === 'ready' && (
        <ClassProgressDashboard
          scope={{ schoolId: persona.school_id, classId: schoolClass.class_id, role: persona.role }}
          learners={state.data}
        />
      )}

      {state.status === 'ready' && (
        <ClassCurriculumAssignments
          scope={{ schoolId: persona.school_id, classId: schoolClass.class_id, role: persona.role }}
          learners={state.data}
        />
      )}

      <div className="workspace-section">
        <h3>Enrolled learners{state.status === 'ready' ? ` (${state.data.length})` : ''}</h3>
        {rosterError && <p role="alert" className="error-message">{rosterError}</p>}
        {state.status === 'loading' && <p role="status">Loading class roster…</p>}
        {state.status === 'error' && <p role="alert" className="error-message">{state.message}</p>}
        {state.status === 'ready' && state.data.length === 0 && (
          <p className="empty-state">No learners have been enrolled in this class.</p>
        )}
        {state.status === 'ready' && state.data.length > 0 && (
          <ul className="learner-list">
            {state.data.map((learner) => (
              <li className="learner-row" key={learner.learner_id}>
                <span className="learner-avatar" aria-hidden="true">
                  {learner.display_name.slice(0, 1).toUpperCase()}
                </span>
                <span className="learner-details row-title">{learner.display_name}</span>
                {persona.role === 'administrator' && (
                  <button className="secondary-button" disabled={busy} onClick={() => void removeLearner(learner)}>
                    Remove enrollment
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

export default function SchoolDashboard({ persona }: { persona: StaffPersona }) {
  const [state, setState] = useState<LoadState<{
    classes: SchoolClass[]
    teachers: SchoolStaff[]
  }>>({ status: 'loading' })
  const [selectedClassId, setSelectedClassId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [revision, setRevision] = useState(0)

  const administrator = persona.role === 'administrator'

  useEffect(() => {
    let cancelled = false
    Promise.all([
      loadSchoolClasses(persona.school_id, persona.role),
      administrator ? loadSchoolStaff(persona.school_id) : Promise.resolve([]),
    ])
      .then(([classes, staff]) => {
        if (!cancelled) setState({
          status: 'ready',
          data: { classes, teachers: staff.filter((member) => member.role === 'teacher') },
        })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'error', message: errorMessage(error) })
      })
    return () => { cancelled = true }
  }, [persona.school_id, persona.role, administrator, revision])

  function refresh() {
    setState({ status: 'loading' })
    setRevision((value) => value + 1)
  }

  async function addClass() {
    if (!administrator || !name.trim() || busy) return
    setBusy(true)
    setActionError('')
    try {
      const created = await createSchoolClass(persona.school_id, name.trim())
      setName('')
      setSelectedClassId(created.class_id)
      refresh()
    } catch (error: unknown) {
      setActionError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  const selected = state.status === 'ready'
    ? state.data.classes.find((schoolClass) => schoolClass.class_id === selectedClassId)
    : undefined

  return (
    <section>
      <div className="page-heading">
        <h1>{administrator ? 'Administrator dashboard' : 'Teacher dashboard'}</h1>
        <p>{persona.school_name}</p>
      </div>

      {state.status === 'loading' && <p role="status">Loading classes…</p>}
      {state.status === 'error' && (
        <div>
          <p role="alert" className="error-message">{state.message}</p>
          <button className="secondary-button" onClick={refresh}>Retry</button>
        </div>
      )}

      {state.status === 'ready' && selected && (
        <ClassRoster
          key={selected.class_id}
          persona={persona}
          schoolClass={selected}
          teachers={state.data.teachers}
          onBack={() => setSelectedClassId(null)}
        />
      )}

      {state.status === 'ready' && !selected && (
        <div className="workspace-section">
          <div className="school-summary">
            <div className="curriculum-panel school-stat">
              <p>{administrator ? 'School classes' : 'Assigned classes'}</p>
              <strong>{state.data.classes.length}</strong>
            </div>
            {administrator && (
              <div className="curriculum-panel school-stat">
                <p>Active teachers</p>
                <strong>{state.data.teachers.length}</strong>
              </div>
            )}
          </div>

          {administrator && (
            <TeacherAccessManagement
              schoolId={persona.school_id}
              teachers={state.data.teachers}
              onChange={refresh}
            />
          )}

          {administrator && (
            <article className="curriculum-panel school-management-panel">
              <h3>Create a class</h3>
              <form onSubmit={(event) => { event.preventDefault(); void addClass() }}>
                <label className="school-field">
                  Class name
                  <input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required />
                </label>
                <button className="primary-button" type="submit" disabled={busy || !name.trim()}>
                  {busy ? 'Creating…' : 'Create class'}
                </button>
              </form>
              {actionError && <p role="alert" className="error-message">{actionError}</p>}
            </article>
          )}

          <div className="workspace-section">
            <h2>Classes</h2>
            {state.data.classes.length === 0 ? (
              <p className="empty-state">No classes are available in this workspace.</p>
            ) : (
              <ul className="learner-list">
                {state.data.classes.map((schoolClass) => (
                  <li key={schoolClass.class_id}>
                    <button
                      className="learner-row browse-row"
                      onClick={() => setSelectedClassId(schoolClass.class_id)}
                    >
                      <span className="learner-details">
                        <span className="row-title">{schoolClass.display_name}</span>
                      </span>
                      <span aria-hidden="true">›</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
