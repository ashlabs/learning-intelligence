import { useEffect, useMemo, useRef, useState } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { classSelectionSearch, readClassSelection } from '../services/workspaceRoutes'
import { createPortal } from 'react-dom'
import {
  loadAssociatedCurricula, loadSchoolContext, loadSchoolCurriculumProgress,
} from '../services/api'
import type {
  ClassAssignmentScope, ClassLearner,
} from '../services/api'
import {
  classCurriculumGroups, classProgressMatches, curriculumGroupKey,
} from '../services/classProgress'
import type { ClassAssignmentProgress, ClassLearnerProgress } from '../services/classProgress'
import { ClassAssignedChecks } from './ClassAssignedChecks'
import type { ClassCheckRecipient } from './ClassAssignedChecks'
import { CurriculumNavigation } from './CurriculumNavigation'
import { buildCurriculumNavigation, classNavigationRows, findNavigationNode } from '../services/curriculumNavigation'
import type { NavigationSelection } from '../services/curriculumNavigation'
import { teacherProgressRows, teacherProgressSummary } from '../services/teacherOverview'
import { TeacherClassOverview } from './TeacherClassOverview'

export type TeacherClassView = 'overview' | 'checks' | 'assignments' | 'learners'

async function loadLearnerClassProgress(
  scope: ClassAssignmentScope,
  learner: ClassLearner,
): Promise<ClassLearnerProgress> {
  try {
    const context = await loadSchoolContext(scope, learner.learner_id)
    if (!context) return { learner, assignments: [], unavailable: false }
    if (context.learner_id !== learner.learner_id || context.school_class_id !== scope.classId ||
      context.status !== 'active') throw new Error('Class context mismatch')

    const entries = await loadAssociatedCurricula(learner.learner_id, context.context_id, scope)
    const assignments: ClassAssignmentProgress[] = []
    // Keep the request fan-out modest for a demonstration-size class.
    for (const { association, published } of entries.filter((entry) => entry.association.status === 'active')) {
      if (association.learning_context_id !== context.context_id ||
        (published && association.curriculum_id !== published.curriculum.curriculum_id)) {
        throw new Error('Assignment scope mismatch')
      }
      if (!published) {
        assignments.push({ association, published: null, progress: null })
        continue
      }
      try {
        const progress = await loadSchoolCurriculumProgress(
          scope, learner.learner_id, context.context_id, association.curriculum_association_id,
        )
        if (!classProgressMatches(progress, learner.learner_id, context.context_id, association, published)) {
          throw new Error('Class progress scope or revision mismatch')
        }
        assignments.push({ association, published, progress })
      } catch {
        assignments.push({ association, published, progress: null })
      }
    }
    return { learner, assignments, unavailable: false }
  } catch {
    return { learner, assignments: [], unavailable: true }
  }
}

function localToday() {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

export function ClassProgressDashboard({
  scope, learners, navigationHost, teacherView, onTeacherViewChange,
}: {
  scope: ClassAssignmentScope
  learners: ClassLearner[]
  navigationHost?: HTMLElement | null
  teacherView?: TeacherClassView
  onTeacherViewChange?: (view: TeacherClassView) => void
}) {
  const { schoolId, classId, role } = scope
  const [records, setRecords] = useState<ClassLearnerProgress[] | null>(null)
  const [refresh, setRefresh] = useState(0)
  const { parts, go, search } = useWorkspaceNavigation()
  const { group: selectedKey, selection: navigationSelection } = readClassSelection(search)
  function updateSelection(groupKey: string, selection: NavigationSelection | null, overview = false) {
    const target = overview ? ['classes', classId, role === 'teacher' ? 'overview' : 'progress'] : parts
    go(target, classSelectionSearch(groupKey, selection))
  }
  const progressSection = useRef<HTMLElement | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      const currentScope = { schoolId, classId, role }
      const results: ClassLearnerProgress[] = []
      for (let offset = 0; offset < learners.length; offset += 4) {
        results.push(...await Promise.all(learners.slice(offset, offset + 4).map(
          (learner) => loadLearnerClassProgress(currentScope, learner),
        )))
        if (cancelled) return
      }
      if (!cancelled) setRecords(results)
    }
    void load()
    return () => { cancelled = true }
  }, [schoolId, classId, role, learners, refresh])

  const groups = useMemo(() => classCurriculumGroups(records ?? []), [records])
  const selected = selectedKey ? groups.find((group) => curriculumGroupKey(group) === selectedKey) : groups[0]
  const recipients = useMemo<ClassCheckRecipient[]>(() => {
    if (!selected || !records) return []
    return records.flatMap((record) => {
      if (record.unavailable) return []
      const active = record.assignments.filter((assignment) => assignment.association.status === 'active')
      const matches = active.filter((assignment) => assignment.published &&
        curriculumGroupKey(assignment.published) === curriculumGroupKey(selected))
      if (matches.length !== 1 || active.some((assignment) => !assignment.published &&
        assignment.association.curriculum_id === selected.curriculum.curriculum_id)) return []
      const entry = matches[0]
      return [{
        learnerId: record.learner.learner_id,
        displayName: record.learner.display_name,
        contextId: entry.association.learning_context_id,
        associationId: entry.association.curriculum_association_id,
        revision: selected.curriculum.draft_revision,
      }]
    })
  }, [selected, records])
  const selection = selected && selectedKey === curriculumGroupKey(selected) ? navigationSelection : null
  const today = localToday()
  const rows = useMemo(() => selected && records ? teacherProgressRows(records, selected, selection, today) : [],
    [selected, records, selection, today])
  const ready = rows.flatMap((row) => row.analysis ? [row.analysis] : [])
  const { total: totalDirect, reached: totalReached, checkIns: reviews, unavailable } = teacherProgressSummary(rows)
  const anyFailures = records?.some((record) => record.unavailable ||
    record.assignments.some((item) => !item.published || !item.progress))
  const treeGroups = useMemo(() => groups.map((group) => {
    const available = classNavigationRows(records ?? [], group)
      .filter((row) => row.status === 'ready' || row.status === 'unavailable')
    return {
      key: curriculumGroupKey(group),
      context: `Revision ${group.curriculum.draft_revision}`,
      root: buildCurriculumNavigation(group, available.map((row) => row.progress),
        available.flatMap((row) => row.entry ? [row.entry.association] : []), true),
    }
  }), [groups, records])
  const selectedTree = selected && treeGroups.find((group) => group.key === curriculumGroupKey(selected))
  const selectedContent = selectedTree && selection ? findNavigationNode(selectedTree.root, selection) : undefined

  function selectNode(groupKey: string, next: NavigationSelection) {
    updateSelection(groupKey, next, true)
    const target = progressSection.current ?? document.getElementById('workspace-main')
    target?.scrollIntoView({ block: 'start' })
  }

  const navigation = navigationHost && records !== null && createPortal(
    <CurriculumNavigation teacher groups={treeGroups}
      selected={selected ? { groupKey: curriculumGroupKey(selected), ...(selection ?? {
        kind: 'curriculum' as const, id: selected.curriculum.curriculum_id,
      }) } : undefined}
      onSelect={({ groupKey, kind, id }) => selectNode(groupKey, { kind, id })} />,
    navigationHost,
  )

  function refreshProgress() {
    setRecords(null)
    setRefresh((value) => value + 1)
  }

  if (teacherView) {
    const checks = teacherView === 'checks'
    if (teacherView === 'assignments' || teacherView === 'learners') return <>{navigation}</>
    return <>
      {navigation}
      <section className="teacher-progress-workspace class-progress-dashboard" ref={progressSection}>
        <div className="teacher-view-toolbar">
          {selected ? <label className="teacher-curriculum-picker">Curriculum
            <select value={curriculumGroupKey(selected)} onChange={(event) => {
              updateSelection(event.target.value, null)
            }}>
              {groups.map((group) => <option key={curriculumGroupKey(group)} value={curriculumGroupKey(group)}>
                {group.curriculum.title} · Revision {group.curriculum.draft_revision}
              </option>)}
            </select>
          </label> : <h3>{checks ? 'Assigned skill checks' : 'Class learning progress'}</h3>}
          <button className="secondary-button" disabled={records === null} onClick={refreshProgress}>Refresh progress</button>
        </div>
        {records !== null && selectedKey && !selected && <p role="alert">This curriculum revision is not available in the class. <button className="text-button" onClick={() => go(parts)}>View available curricula</button></p>}
        {records !== null && navigationSelection && selected && !selectedContent && <p role="alert">The selected content is not available in this revision. <button className="text-button" onClick={() => updateSelection(curriculumGroupKey(selected), null)}>View whole curriculum</button></p>}
        {records === null ? <p role="status">Loading authorized class progress…</p> : !learners.length ?
          <p>No enrolled learners in this class.</p> : !selected ? <>
            <p>{anyFailures ? 'Curriculum progress is unavailable. Refresh to try again.'
              : 'Assign a published curriculum to see class progress.'}</p>
            <button className="primary-button" onClick={() => onTeacherViewChange?.('assignments')}>Manage curriculum assignments</button>
          </> : navigationSelection && !selectedContent ? null : checks ? <>
            <p className="progress-note">Checks apply to the whole published curriculum revision, not the selected tree node. {recipients.length} of {learners.length} enrolled learners have an unambiguous current assignment.</p>
            <ClassAssignedChecks key={curriculumGroupKey(selected)} scope={scope} recipients={recipients} compact />
          </> : <>
            {selectedContent && selectedContent.kind !== 'curriculum' && (
              <div className="teacher-scope-selection">
                <div><h3>{selectedContent.title}</h3>{selectedContent.target && <p className="progress-note">{selectedContent.target}</p>}</div>
                <button className="text-button" onClick={() => updateSelection(curriculumGroupKey(selected), null)}>View whole curriculum</button>
              </div>
            )}
            <TeacherClassOverview key={curriculumGroupKey(selected)} rows={rows} published={selected} today={today}
              scoped={Boolean(selectedContent && selectedContent.kind !== 'curriculum')}
              onSelect={(next) => selectNode(curriculumGroupKey(selected), next)}
              onChecks={() => onTeacherViewChange?.('checks')} />
          </>}
      </section>
    </>
  }

  return (
    <section className="curriculum-panel class-progress-dashboard" ref={progressSection}>
      {navigation}
      <div className="learner-progress-heading">
        <h3>Class learning progress</h3>
        <button className="secondary-button" disabled={records === null} onClick={refreshProgress}>Refresh progress</button>
      </div>
      {!learners.length ? <p>Enroll learners to view class progress.</p>
        : records === null ? <p role="status">Loading authorized class progress…</p>
          : !selected ? <p>{anyFailures ? 'Curriculum progress is unavailable. Refresh to try again.'
            : 'Assign a published curriculum to see class progress.'}</p>
            : (
              <>
                <label className="school-field">
                  Curriculum
                  <select value={curriculumGroupKey(selected)} onChange={(event) => { updateSelection(event.target.value, null) }}>
                    {groups.map((group) => (
                      <option key={curriculumGroupKey(group)} value={curriculumGroupKey(group)}>
                        {group.curriculum.title} · Revision {group.curriculum.draft_revision}
                      </option>
                    ))}
                  </select>
                </label>

                {selectedContent && selectedContent.kind !== 'curriculum' && (
                  <div className="learner-progress-heading class-tree-selection">
                    <div><h4>{selectedContent.title}</h4><p className="progress-note">{selectedContent.target ?? 'Selected curriculum content'}</p></div>
                    <button className="text-button" onClick={() => updateSelection(curriculumGroupKey(selected), null)}>View whole curriculum</button>
                  </div>
                )}
                <div className="school-summary class-progress-summary">
                  <div className="school-stat"><p>Progress available</p><strong>{ready.length}/{learners.length}</strong></div>
                  <div className="school-stat"><p>Direct objective goals reached</p><strong>{totalDirect ? `${totalReached}/${totalDirect}` : '—'}</strong></div>
                  <div className="school-stat"><p>Curriculum-wide check-ins</p><strong>{reviews}</strong></div>
                </div>
                {totalDirect > 0 && (
                  <progress className="class-progress-bar" aria-label="Class direct objective goals reached"
                    value={totalReached} max={totalDirect} />
                )}
                <p className="progress-note">
                  Counts include available learner–objective pairs for this revision only.
                  Canonical evidence may reflect learning outside this class; it is not full objective mastery.
                  Related-only and unsupported objectives are excluded.
                </p>
                {unavailable > 0 && <p role="status">{unavailable} learner records unavailable; not counted as incomplete.</p>}

                <h4>Educator check-ins (whole curriculum)</h4>
                <div className="class-progress-table-wrap">
                  <table className="class-progress-table">
                    <thead><tr><th>Learner</th><th>Direct goals</th><th>Suggested next step</th></tr></thead>
                    <tbody>
                      {[...rows].sort((a, b) => Number(b.analysis?.intervention.priority === 'review') -
                        Number(a.analysis?.intervention.priority === 'review') ||
                        a.learner.display_name.localeCompare(b.learner.display_name)).map((row) => (
                        <tr key={row.learner.learner_id}>
                          <td>{row.learner.display_name}</td>
                          <td>{row.metric.total ? `${row.metric.reached}/${row.metric.total}` : '—'}</td>
                          <td>{row.analysis ? (
                            <>
                              <strong className={row.analysis.intervention.priority === 'review' ? 'class-check-in' : undefined}>
                                {row.analysis.intervention.label}
                              </strong>
                              <div className="progress-note">{row.analysis.intervention.detail}</div>
                            </>
                          ) : row.status === 'not_assigned' ? 'Not assigned this curriculum'
                            : row.status === 'different_revision' ? 'Different curriculum revision'
                              : 'Progress unavailable'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {(!selection || selection.kind === 'curriculum') && <details className="class-unit-progress">
                  <summary>Class progress by unit</summary>
                  {selected.structure.units.map((unit) => {
                    const unitSummaries = ready.flatMap((item) => item.units.filter((entry) => entry.unitId === unit.unit_id))
                    const direct = unitSummaries.reduce((sum, item) => sum + item.summary.directObjectives, 0)
                    const reached = unitSummaries.reduce((sum, item) => sum + item.summary.counts.reached, 0)
                    return (
                      <div className="curriculum-goal" key={unit.unit_id}>
                        <div className="learner-progress-heading"><strong>{unit.title}</strong><span>{direct ? `${reached}/${direct}` : 'No direct coverage'}</span></div>
                        {direct > 0 && <progress aria-label={`${unit.title} direct objective goals reached`} value={reached} max={direct} />}
                      </div>
                    )
                  })}
                </details>}
                {selection && selection.kind !== 'curriculum' && <p className="progress-note">Assigned checks below apply to the whole selected published curriculum revision.</p>}
                <ClassAssignedChecks key={curriculumGroupKey(selected)} scope={scope} recipients={recipients} />
                <p className="progress-note">Recommendations are evidence-based suggestions for educators, not predictions or student risk labels.</p>
              </>
            )}
    </section>
  )
}
