import { useEffect, useState } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { createPortal } from 'react-dom'
import { loadClassRoster, loadSchoolClasses } from '../services/api'
import type { ClassAssignmentScope, ClassLearner, SchoolClass, StaffPersona } from '../services/api'
import { ClassCurriculumAssignments } from './ClassCurriculumAssignments'
import { ClassProgressDashboard } from './ClassProgressDashboard'
import type { TeacherClassView } from './ClassProgressDashboard'
import { AdministratorDashboard } from './AdministratorDashboard'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; message: string }

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

function TeacherClassRoster({ persona, schoolClass, onBack, navigationHost }: {
  persona: StaffPersona
  schoolClass: SchoolClass
  onBack: () => void
  navigationHost?: HTMLElement | null
}) {
  const [state, setState] = useState<LoadState<ClassLearner[]>>({ status: 'loading' })
  const [rosterRevision, setRosterRevision] = useState(0)
  const { parts, go, search } = useWorkspaceNavigation()
  const teacherView = (parts[2] ?? 'overview') as TeacherClassView
  function setTeacherView(view: TeacherClassView) {
    go(['classes', schoolClass.class_id, view], search)
  }
  const [progressRevision, setProgressRevision] = useState(0)

  useEffect(() => {
    let cancelled = false
    loadClassRoster(persona.school_id, schoolClass.class_id, 'teacher')
      .then((data) => {
        if (!cancelled) setState({ status: 'ready', data })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'error', message: errorMessage(error) })
      })
    return () => { cancelled = true }
  }, [persona.school_id, schoolClass.class_id, rosterRevision])

  function refreshRoster() {
    setState({ status: 'loading' })
    setRosterRevision((value) => value + 1)
  }

  const scope: ClassAssignmentScope = { schoolId: persona.school_id, classId: schoolClass.class_id, role: 'teacher' }
  const views: { id: TeacherClassView; label: string }[] = [
    { id: 'overview', label: 'Overview' }, { id: 'checks', label: 'Skill checks' },
    { id: 'assignments', label: 'Curriculum assignments' }, { id: 'learners', label: 'Learners' },
  ]
  return <section className="teacher-class-workspace">
    <div className="teacher-class-heading">
      <div><button className="text-button" onClick={onBack}>← All classes</button><h2>{schoolClass.display_name}</h2></div>
      {state.status === 'ready' && <span className="progress-note">{state.data.length} enrolled learner{state.data.length === 1 ? '' : 's'}</span>}
    </div>
    {state.status === 'loading' && <p role="status">Loading class roster…</p>}
    {state.status === 'error' && <><p role="alert" className="error-message">{state.message}</p>
      <button className="secondary-button" onClick={refreshRoster}>Retry</button></>}
    {state.status === 'ready' && <>
      <nav className="teacher-class-nav" aria-label="Class sections">
        {views.map((view) => <button key={view.id} type="button" aria-pressed={teacherView === view.id}
          onClick={() => setTeacherView(view.id)}>{view.label}</button>)}
      </nav>
      <ClassProgressDashboard key={progressRevision} scope={scope} learners={state.data} navigationHost={navigationHost}
        teacherView={teacherView} onTeacherViewChange={setTeacherView} />
      {teacherView === 'assignments' && <div className="teacher-assignment-workspace">
        <ClassCurriculumAssignments scope={scope} learners={state.data}
          onChange={() => setProgressRevision((value) => value + 1)} />
      </div>}
      {teacherView === 'learners' && <section className="teacher-roster">
        <div className="teacher-section-heading"><h3>Enrolled learners ({state.data.length})</h3>
          <button className="secondary-button" onClick={refreshRoster}>Refresh roster</button></div>
        {state.data.length ? <ul>{[...state.data].sort((a, b) => a.display_name.localeCompare(b.display_name)).map((learner) =>
          <li key={learner.learner_id}>{learner.display_name}</li>)}</ul> :
          <p>No learners have been enrolled in this class.</p>}
      </section>}
    </>}
  </section>
}

function TeacherDashboard({ persona, navigationHost }: { persona: StaffPersona; navigationHost?: HTMLElement | null }) {
  const [state, setState] = useState<LoadState<SchoolClass[]>>({ status: 'loading' })
  const { parts, go } = useWorkspaceNavigation()
  const selectedClassId = parts[0] === 'classes' ? parts[1] : null
  function setSelectedClassId(id: string | null) { go(id ? ['classes', id, 'overview'] : ['classes']) }
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    let cancelled = false
    loadSchoolClasses(persona.school_id, 'teacher')
      .then((data) => {
        if (data.some((item) => item.school_id !== persona.school_id)) throw new Error('Class school scope mismatch.')
        const classes = data.filter((item) => item.is_active)
        if (!cancelled) {
          setState({ status: 'ready', data: classes })
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'error', message: errorMessage(error) })
      })
    return () => { cancelled = true }
  }, [persona.school_id, revision])

  const selected = state.status === 'ready' ? state.data.find((schoolClass) => schoolClass.class_id === selectedClassId) : undefined

  return (
    <section>
      {state.status === 'ready' && navigationHost && createPortal(
        <div className="sidebar-class-select">
          <label>Class
            <select value={selected?.class_id ?? ''} onChange={(event) => setSelectedClassId(event.target.value || null)}>
              <option value="">All assigned classes</option>
              {state.data.map((schoolClass) => <option key={schoolClass.class_id} value={schoolClass.class_id}>{schoolClass.display_name}</option>)}
            </select>
          </label>
        </div>, navigationHost,
      )}
      <div className="page-heading"><h1>Teacher dashboard</h1><p>{persona.school_name}</p></div>
      {state.status === 'loading' && <p role="status">Loading classes…</p>}
      {state.status === 'error' && <div>
        <p role="alert" className="error-message">{state.message}</p>
        <button className="secondary-button" onClick={() => { setState({ status: 'loading' }); setRevision((value) => value + 1) }}>Retry</button>
      </div>}
      {state.status === 'ready' && selected && <TeacherClassRoster key={selected.class_id}
        persona={persona} schoolClass={selected} onBack={() => setSelectedClassId(null)} navigationHost={navigationHost} />}
      {state.status === 'ready' && selectedClassId && !selected && <p role="alert" className="error-message">This class is not in your assigned scope.</p>}
      {state.status === 'ready' && !selected && <div className="workspace-section">
        <h2>Assigned classes ({state.data.length})</h2>
        {state.data.length === 0 ? <p className="empty-state">No classes are available in this workspace.</p> :
          <ul className="learner-list">
            {state.data.map((schoolClass) => <li key={schoolClass.class_id}>
              <button className="learner-row browse-row" onClick={() => setSelectedClassId(schoolClass.class_id)}>
                <span className="learner-details"><span className="row-title">{schoolClass.display_name}</span></span>
                <span aria-hidden="true">›</span>
              </button>
            </li>)}
          </ul>}
      </div>}
    </section>
  )
}

export default function SchoolDashboard({ persona, navigationHost }: { persona: StaffPersona; navigationHost?: HTMLElement | null }) {
  return persona.role === 'administrator' ?
    <AdministratorDashboard key={persona.school_id} persona={persona} navigationHost={navigationHost} /> :
    <TeacherDashboard key={persona.school_id} persona={persona} navigationHost={navigationHost} />
}
