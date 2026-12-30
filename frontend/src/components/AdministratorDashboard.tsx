import { useEffect, useState } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import {
  assignClassTeacher, createSchoolClass, loadClassRoster, loadSchoolClasses, loadSchoolLearners,
  loadSchoolStaff, removeClassEnrollment,
} from '../services/api'
import type { ClassAssignmentScope, ClassLearner, SchoolClass, StaffPersona } from '../services/api'
import { filterSchoolLearners, schoolDirectory, schoolSummary, selectableClass } from '../services/schoolAdministration'
import type { SchoolDirectory } from '../services/schoolAdministration'
import { ClassCurriculumAssignments } from './ClassCurriculumAssignments'
import { ClassProgressDashboard } from './ClassProgressDashboard'
import { LearnerEnrollmentManagement, TeacherAccessManagement } from './SchoolManagement'
import { ParentAccessManagement } from './ParentAccessManagement'

type AdminView = 'overview' | 'classes' | 'learners' | 'teachers' | 'parents'
type ClassView = 'learners' | 'enrollment' | 'teachers' | 'curricula' | 'progress' | 'checks'

function messageFor(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

const schoolViews: { id: AdminView; label: string }[] = [
  { id: 'overview', label: 'Overview' }, { id: 'classes', label: 'Classes' },
  { id: 'learners', label: 'Learners' }, { id: 'teachers', label: 'Teacher access' }, { id: 'parents', label: 'Parent access' },
]
const classViews: { id: ClassView; label: string }[] = [
  { id: 'learners', label: 'Learners' }, { id: 'enrollment', label: 'Enrollment' },
  { id: 'teachers', label: 'Teachers' }, { id: 'curricula', label: 'Curriculum assignments' },
  { id: 'progress', label: 'Progress' }, { id: 'checks', label: 'Skill checks' },
]

function ClassList({ classes, onOpen }: { classes: SchoolClass[]; onOpen: (schoolClass: SchoolClass) => void }) {
  return classes.length ? <ul className="admin-directory-list">
    {classes.map((schoolClass) => <li key={schoolClass.class_id}>
      <strong>{schoolClass.display_name}</strong>
      {schoolClass.is_active ? <button className="secondary-button" onClick={() => onOpen(schoolClass)}>Open class</button> :
        <span className="progress-note">Inactive</span>}
    </li>)}
  </ul> : <p className="empty-state">No matching classes.</p>
}

function SchoolLearnerList({ learners, onParent }: { learners: ClassLearner[]; onParent: (learnerId: string) => void }) {
  const [search, setSearch] = useState('')
  const visible = filterSchoolLearners(learners, search)
  return <section className="admin-management-section">
    <div className="admin-section-heading">
      <h3>School learners ({learners.length})</h3>
      <input type="search" aria-label="Search school learners" placeholder="Find learner" value={search} onChange={(event) => setSearch(event.target.value)} />
    </div>
    <p className="progress-note">Create or enroll learners through a class. Parent access is managed for each learner across their contexts.</p>
    {!visible.length ? <p>{learners.length ? 'No matching learners.' : 'No learners on this school’s roster.'}</p> :
      <ul className="admin-directory-list">
        {visible.map((learner) => <li key={learner.learner_id}>
          <div><strong>{learner.display_name}</strong><p className="progress-note">Learner ID · {learner.learner_id.slice(0, 8)}</p></div>
          <button className="secondary-button" onClick={() => onParent(learner.learner_id)}>Manage parent access</button>
        </li>)}
      </ul>}
  </section>
}

function AdminClassWorkspace({ schoolId, schoolClass, directory, view, onView, onBack, onSchoolChange, onParent, navigationHost }: {
  schoolId: string
  schoolClass: SchoolClass
  directory: SchoolDirectory
  view: ClassView
  onView: (view: ClassView) => void
  onBack: () => void
  onSchoolChange: (notice?: string) => void
  onParent: (learnerId: string) => void
  navigationHost?: HTMLElement | null
}) {
  const [roster, setRoster] = useState<ClassLearner[] | null>(null)
  const [rosterError, setRosterError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [search, setSearch] = useState('')
  const [selectedTeacher, setSelectedTeacher] = useState('')
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const scope: ClassAssignmentScope = { schoolId, classId: schoolClass.class_id, role: 'administrator' }
  const teacher = directory.teachers?.find((item) => item.membership_id === selectedTeacher)

  useEffect(() => {
    let cancelled = false
    loadClassRoster(schoolId, schoolClass.class_id, 'administrator')
      .then((data) => {
        if (new Set(data.map((item) => item.learner_id)).size !== data.length) throw new Error('Ambiguous class roster.')
        if (!cancelled) setRoster(data)
      })
      .catch((error: unknown) => { if (!cancelled) setRosterError(messageFor(error)) })
    return () => { cancelled = true }
  }, [schoolId, schoolClass.class_id, refresh])

  function refreshRoster() {
    setRoster(null); setRosterError(''); setRefresh((value) => value + 1)
  }

  async function assignTeacher() {
    if (busy || !teacher) return
    setBusy(true); setActionError(''); setNotice('')
    try {
      await assignClassTeacher(schoolId, schoolClass.class_id, teacher.membership_id)
      setNotice('Teacher assigned to this class.')
      setSelectedTeacher('')
    } catch (error: unknown) {
      setActionError(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  async function removeLearner(learner: ClassLearner) {
    if (busy || !roster?.some((item) => item.learner_id === learner.learner_id) ||
      !window.confirm(`Remove ${learner.display_name} from ${schoolClass.display_name}? Learning records will be preserved.`)) return
    setBusy(true); setActionError(''); setNotice('')
    try {
      await removeClassEnrollment(schoolId, schoolClass.class_id, learner.learner_id)
      onSchoolChange('Class enrollment removed. Learning records preserved.')
    } catch (error: unknown) {
      setActionError(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  return <section className="admin-class-workspace">
    <div className="admin-section-heading">
      <div><button className="text-button" onClick={onBack}>← All classes</button><h2>{schoolClass.display_name}</h2></div>
      {roster && <p className="progress-note">{roster.length} enrolled learner{roster.length === 1 ? '' : 's'}</p>}
    </div>
    <nav className="teacher-class-nav admin-class-nav" aria-label="Class management">
      {classViews.map((item) => <button type="button" key={item.id} aria-pressed={view === item.id} disabled={busy}
        onClick={() => { setActionError(''); setNotice(''); onView(item.id) }}>{item.label}</button>)}
    </nav>
    {actionError && <p role="alert" className="error-message">{actionError}</p>}
    {notice && <p role="status" className="admin-notice">{notice}</p>}
    {view === 'teachers' ? <section className="admin-management-section">
      <h3>Assign a teacher</h3>
      <p>Choose an active school teacher account. Schoolwide access is managed under Teacher access.</p>
      {!directory.teachers ? <p role="status">Teacher accounts are unavailable. Refresh school data to retry.</p> :
        !directory.teachers.length ? <p>Grant a teacher school access before assigning them to this class.</p> :
        <form className="admin-inline-form" onSubmit={(event) => { event.preventDefault(); void assignTeacher() }}>
          <label className="school-field">Teacher account ID
            <select value={teacher?.membership_id ?? ''} disabled={busy} onChange={(event) => setSelectedTeacher(event.target.value)}>
              <option value="">Choose a teacher</option>
              {directory.teachers.map((item) => <option key={item.membership_id} value={item.membership_id}>{item.account_id}</option>)}
            </select>
          </label>
          <button className="primary-button" disabled={busy || !teacher} type="submit">{busy ? 'Assigning…' : 'Assign teacher'}</button>
        </form>}
    </section> : roster === null ? rosterError ? <>
      <p role="alert" className="error-message">{rosterError}</p><button className="secondary-button" onClick={refreshRoster}>Retry roster</button>
    </> : <p role="status">Loading class roster…</p> : <>
      {view === 'learners' && <section className="admin-management-section">
        <div className="admin-section-heading">
          <h3>Enrolled learners</h3>
          <div className="admin-heading-actions">
            <input type="search" aria-label="Find enrolled learner" placeholder="Find learner" value={search} onChange={(event) => setSearch(event.target.value)} />
            <button className="primary-button" onClick={() => onView('enrollment')}>Enroll learner</button>
          </div>
        </div>
        {!roster.length ? <p>No learners enrolled.</p> : <ul className="admin-directory-list">
          {filterSchoolLearners(roster, search).map((learner) => <li key={learner.learner_id}>
            <div><strong>{learner.display_name}</strong><p className="progress-note">Learner ID · {learner.learner_id.slice(0, 8)}</p></div>
            <div className="admin-row-actions">
              <button className="text-button" disabled={busy} onClick={() => onParent(learner.learner_id)}>Parent access</button>
              <button className="secondary-button admin-revoke" disabled={busy} onClick={() => void removeLearner(learner)}>Remove enrollment</button>
            </div>
          </li>)}
        </ul>}
        {roster.length > 0 && !filterSchoolLearners(roster, search).length && <p>No matching learners.</p>}
      </section>}
      {view === 'enrollment' && <LearnerEnrollmentManagement schoolId={schoolId} classId={schoolClass.class_id}
        roster={roster} schoolLearners={directory.learners} onChange={onSchoolChange} />}
      {view === 'curricula' && <div className="teacher-assignment-workspace"><ClassCurriculumAssignments scope={scope} learners={roster} /></div>}
      {(view === 'progress' || view === 'checks') && <ClassProgressDashboard scope={scope} learners={roster}
        navigationHost={navigationHost} teacherView={view === 'checks' ? 'checks' : 'overview'}
        onTeacherViewChange={(next) => onView(next === 'checks' ? 'checks' : next === 'assignments' ? 'curricula' : 'progress')} />}
    </>}
  </section>
}

export function AdministratorDashboard({ persona, navigationHost }: { persona: StaffPersona; navigationHost?: HTMLElement | null }) {
  const schoolId = persona.school_id
  const { parts, go, search } = useWorkspaceNavigation()
  const view = (parts[0] ?? 'overview') as AdminView
  const classId = view === 'classes' ? parts[1] ?? null : null
  const classView = (view === 'classes' ? parts[2] ?? 'learners' : 'learners') as ClassView
  const parentLearnerId = view === 'parents' ? parts[1] ?? null : null
  function setView(next: AdminView) { go(next === 'overview' ? [] : [next]) }
  function setClassView(next: ClassView) { if (classId) go(['classes', classId, next], next === 'progress' || next === 'checks' ? search : '') }
  function setClassId(id: string | null) { go(id ? ['classes', id, 'learners'] : ['classes']) }
  const [directory, setDirectory] = useState<SchoolDirectory | null>(null)
  const [revision, setRevision] = useState(0)
  const [showCreate, setShowCreate] = useState(false)
  const [className, setClassName] = useState('')
  const [classSearch, setClassSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.allSettled([loadSchoolClasses(schoolId, 'administrator'), loadSchoolStaff(schoolId), loadSchoolLearners(schoolId)])
      .then(([classes, staff, learners]) => {
        if (!cancelled) setDirectory(schoolDirectory(schoolId,
          classes.status === 'fulfilled' ? classes.value : null,
          staff.status === 'fulfilled' ? staff.value : null,
          learners.status === 'fulfilled' ? learners.value : null))
      })
    return () => { cancelled = true }
  }, [schoolId, revision])

  function refreshSchool(message?: string) {
    setNotice(message ?? ''); setError(''); setDirectory(null)
    setRevision((value) => value + 1)
  }

  function openClass(schoolClass: SchoolClass) {
    if (!selectableClass(directory?.classes ?? null, schoolId, schoolClass.class_id)) return
    setClassId(schoolClass.class_id)
  }

  function openParent(learnerId: string) {
    go(directory?.learners?.some((item) => item.learner_id === learnerId) ? ['parents', learnerId] : ['parents'])
  }

  async function createClass() {
    if (busy || !className.trim()) return
    setBusy(true); setError(''); setNotice('')
    try {
      const created = await createSchoolClass(schoolId, className.trim())
      setClassName(''); setShowCreate(false)
      setClassId(created.school_id === schoolId && created.is_active ? created.class_id : null)
      refreshSchool('Class created.')
    } catch (failure: unknown) {
      setError(messageFor(failure))
    } finally {
      setBusy(false)
    }
  }

  const selectedClass = selectableClass(directory?.classes ?? null, schoolId, classId)
  const summary = directory ? schoolSummary(directory) : null
  const classes = [...(directory?.classes ?? [])].sort((a, b) => a.display_name.localeCompare(b.display_name))
  const unavailable = directory ? [
    directory.classes === null ? 'classes' : '', directory.teachers === null ? 'teacher accounts' : '',
    directory.learners === null ? 'learners' : '',
  ].filter(Boolean) : []

  return <section className="admin-workspace">
    <div className="admin-page-heading">
      <div className="page-heading"><h1>Administrator dashboard</h1><p>{persona.school_name}</p></div>
      <button className="secondary-button" disabled={busy || directory === null} onClick={() => refreshSchool()}>Refresh school data</button>
    </div>
    <nav className="teacher-class-nav admin-school-nav" aria-label="School administration">
      {schoolViews.map((item) => <button type="button" key={item.id} aria-pressed={view === item.id}
        disabled={busy} onClick={() => { setView(item.id); setError(''); setNotice('') }}>{item.label}</button>)}
    </nav>
    {notice && <p className="admin-notice" role="status">{notice}</p>}
    {error && <p role="alert" className="error-message">{error}</p>}
    {directory === null || !summary ? <p role="status">Loading school directory…</p> : <>
      {unavailable.length > 0 && <p className="parent-coverage-note" role="status">Unavailable school records: {unavailable.join(', ')}. Refresh school data to retry.</p>}
      {view === 'overview' && <>
        <section className="admin-metric-strip" aria-label="School overview">
          <div><span>Active classes</span><strong>{summary.activeClasses ?? '—'}</strong></div>
          <div><span>Active teacher accounts</span><strong>{summary.teachers ?? '—'}</strong></div>
          <div><span>School learners</span><strong>{summary.learners ?? '—'}</strong></div>
        </section>
        <div className="admin-overview-grid">
          <section>
            <div className="admin-section-heading"><h3>Classes</h3>
              <button className="primary-button" onClick={() => { setClassId(null); setShowCreate(true) }}>Create class</button></div>
            {directory.classes === null ? <p>Class directory unavailable.</p> :
              classes.length ? <ClassList classes={classes.slice(0, 5)} onOpen={openClass} /> : <p>No classes configured.</p>}
            {classes.length > 5 && <button className="text-button" onClick={() => { setClassId(null) }}>View all classes</button>}
          </section>
          <aside className="admin-overview-aside">
            <h3>School management</h3>
            <ul className="admin-task-list">
              <li><button className="text-button" onClick={() => { setClassId(null) }}>Manage enrollment</button><p>Select a class to enroll or onboard learners.</p></li>
              <li><button className="text-button" onClick={() => setView('teachers')}>Manage teacher access</button><p>Grant or revoke school access.</p></li>
              <li><button className="text-button" onClick={() => setView('parents')}>Manage parent access</button><p>Link verified parent accounts to school learners.</p></li>
            </ul>
          </aside>
        </div>
      </>}
      {view === 'classes' && classId && !selectedClass && <p role="alert" className="error-message">This class is not available in your school directory.</p>}
      {view === 'classes' && (selectedClass ? <AdminClassWorkspace key={selectedClass.class_id} schoolId={schoolId} schoolClass={selectedClass}
        directory={directory} view={classView} onView={setClassView} onBack={() => setClassId(null)}
        onSchoolChange={refreshSchool} onParent={openParent} navigationHost={navigationHost} /> :
        <section className="admin-management-section">
          <div className="admin-section-heading"><h3>School classes</h3>
            <button className="primary-button" disabled={busy} onClick={() => setShowCreate((value) => !value)}>{showCreate ? 'Cancel' : 'Create class'}</button></div>
          {showCreate && <form className="admin-inline-form" onSubmit={(event) => { event.preventDefault(); void createClass() }}>
            <label className="school-field">Class name<input value={className} disabled={busy} onChange={(event) => setClassName(event.target.value)} maxLength={120} required /></label>
            <button className="primary-button" disabled={busy || !className.trim()} type="submit">{busy ? 'Creating…' : 'Create class'}</button>
          </form>}
          {directory.classes === null ? <p>Class directory unavailable.</p> : <>
            <input type="search" className="admin-search" aria-label="Find class" placeholder="Find class" value={classSearch} onChange={(event) => setClassSearch(event.target.value)} />
            <ClassList classes={classes.filter((item) => item.display_name.toLocaleLowerCase().includes(classSearch.trim().toLocaleLowerCase()))} onOpen={openClass} />
          </>}
        </section>)}
      {view === 'learners' && (directory.learners ? <SchoolLearnerList learners={directory.learners} onParent={openParent} /> : <p>School learner directory unavailable.</p>)}
      {view === 'teachers' && (directory.teachers ? <TeacherAccessManagement schoolId={schoolId} teachers={directory.teachers} onChange={refreshSchool} /> :
        <p>Teacher account directory unavailable.</p>)}
      {view === 'parents' && (directory.learners ? <ParentAccessManagement key={parentLearnerId ?? 'choose'} schoolId={schoolId}
        roster={directory.learners} initialLearnerId={parentLearnerId} onLearnerChange={(id) => go(id ? ['parents', id] : ['parents'])} /> : <p>School learner directory unavailable.</p>)}
    </>}
  </section>
}
