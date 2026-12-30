import { useEffect, useMemo, useState } from 'react'
import {
  loadAssociatedCurricula, loadSchoolContext, loadSchoolCurriculumProgress,
} from '../services/api'
import type {
  ClassAssignmentScope, ClassLearner,
} from '../services/api'
import {
  classCurriculumGroups, classProgressMatches, curriculumGroupKey, summarizeClassLearner,
} from '../services/classProgress'
import type { ClassAssignmentProgress, ClassLearnerProgress } from '../services/classProgress'
import { ClassAssignedChecks } from './ClassAssignedChecks'
import type { ClassCheckRecipient } from './ClassAssignedChecks'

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
  scope, learners,
}: {
  scope: ClassAssignmentScope
  learners: ClassLearner[]
}) {
  const { schoolId, classId, role } = scope
  const [records, setRecords] = useState<ClassLearnerProgress[] | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [selectedKey, setSelectedKey] = useState('')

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

  const groups = classCurriculumGroups(records ?? [])
  const selected = groups.find((group) => curriculumGroupKey(group) === selectedKey) ?? groups[0]
  const recipients = useMemo<ClassCheckRecipient[]>(() => {
    if (!selected || !records) return []
    return records.flatMap((record) => {
      if (record.unavailable) return []
      const matches = record.assignments.filter((assignment) => assignment.published &&
        curriculumGroupKey(assignment.published) === curriculumGroupKey(selected))
      if (matches.length !== 1) return []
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
  const rows = selected && records ? records.map((record) => {
    const matches = record.assignments.filter((item) =>
      item.published && curriculumGroupKey(item.published) === curriculumGroupKey(selected),
    )
    const entry = matches.length === 1 ? matches[0] : undefined
    const unknown = record.unavailable || matches.length > 1 || Boolean(
      record.assignments.find((item) => item.association.curriculum_id === selected.curriculum.curriculum_id && !item.published),
    )
    const analysis = !unknown && entry?.progress && entry.published
      ? summarizeClassLearner(entry.published, entry.progress, entry.association, localToday()) : null
    const status = analysis ? 'ready'
      : unknown || entry ? 'unavailable'
        : record.assignments.some((item) => item.association.curriculum_id === selected.curriculum.curriculum_id)
          ? 'different_revision' : 'not_assigned'
    return { learner: record.learner, analysis, status }
  }) : []
  const ready = rows.flatMap((row) => row.analysis ? [row.analysis] : [])
  const totalDirect = ready.reduce((sum, item) => sum + item.summary.directObjectives, 0)
  const totalReached = ready.reduce((sum, item) => sum + item.summary.counts.reached, 0)
  const reviews = ready.filter((item) => item.intervention.priority === 'review').length
  const unavailable = rows.filter((row) => row.status === 'unavailable').length
  const anyFailures = records?.some((record) => record.unavailable ||
    record.assignments.some((item) => !item.published || !item.progress))

  return (
    <section className="curriculum-panel class-progress-dashboard">
      <div className="learner-progress-heading">
        <h3>Class learning progress</h3>
        <button className="secondary-button" disabled={records === null} onClick={() => {
          setRecords(null)
          setRefresh((value) => value + 1)
        }}>Refresh progress</button>
      </div>
      {!learners.length ? <p>Enroll learners to view class progress.</p>
        : records === null ? <p role="status">Loading authorized class progress…</p>
          : !selected ? <p>{anyFailures ? 'Curriculum progress is unavailable. Refresh to try again.'
            : 'Assign a published curriculum to see class progress.'}</p>
            : (
              <>
                <label className="school-field">
                  Curriculum
                  <select value={curriculumGroupKey(selected)} onChange={(event) => setSelectedKey(event.target.value)}>
                    {groups.map((group) => (
                      <option key={curriculumGroupKey(group)} value={curriculumGroupKey(group)}>
                        {group.curriculum.title} · Revision {group.curriculum.draft_revision}
                      </option>
                    ))}
                  </select>
                </label>

                <div className="school-summary class-progress-summary">
                  <div className="school-stat"><p>Progress available</p><strong>{ready.length}/{learners.length}</strong></div>
                  <div className="school-stat"><p>Direct objective goals reached</p><strong>{totalDirect ? `${totalReached}/${totalDirect}` : '—'}</strong></div>
                  <div className="school-stat"><p>Suggested check-ins</p><strong>{reviews}</strong></div>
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

                <h4>Educator check-ins</h4>
                <div className="class-progress-table-wrap">
                  <table className="class-progress-table">
                    <thead><tr><th>Learner</th><th>Direct goals</th><th>Suggested next step</th></tr></thead>
                    <tbody>
                      {[...rows].sort((a, b) => Number(b.analysis?.intervention.priority === 'review') -
                        Number(a.analysis?.intervention.priority === 'review') ||
                        a.learner.display_name.localeCompare(b.learner.display_name)).map((row) => (
                        <tr key={row.learner.learner_id}>
                          <td>{row.learner.display_name}</td>
                          <td>{row.analysis?.summary.directObjectives ? `${row.analysis.summary.counts.reached}/${row.analysis.summary.directObjectives}` : '—'}</td>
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

                <details className="class-unit-progress">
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
                </details>
                <ClassAssignedChecks key={curriculumGroupKey(selected)} scope={scope} recipients={recipients} />
                <p className="progress-note">Recommendations are evidence-based suggestions for educators, not predictions or student risk labels.</p>
              </>
            )}
    </section>
  )
}
