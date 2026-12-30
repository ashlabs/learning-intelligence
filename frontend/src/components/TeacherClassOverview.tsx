import { useMemo, useState } from 'react'
import type { PublishedCurriculum } from '../services/api'
import type { NavigationSelection } from '../services/curriculumNavigation'
import { filterTeacherRows, teacherMilestones, teacherProgressSummary } from '../services/teacherOverview'
import type { TeacherMilestone, TeacherProgressRow } from '../services/teacherOverview'

function MilestoneList({ items, onSelect }: { items: TeacherMilestone[]; onSelect: (selection: NavigationSelection) => void }) {
  const [expanded, setExpanded] = useState(false)
  return <>
    <ul className="teacher-milestone-list">
      {(expanded ? items : items.slice(0, 4)).map((item) => (
        <li key={`${item.selection.kind}:${item.selection.id}:${item.date}`}>
          <time dateTime={item.date}>{item.date}</time>
          <div>
            <button className="text-button" onClick={() => onSelect(item.selection)}>{item.title}</button>
            <p className="progress-note">{item.learners} learner{item.learners === 1 ? '' : 's'} · {item.total
              ? `${item.reached}/${item.total} direct goals reached` : 'No available direct goals'}
              {item.unavailable > 0 && ' · Some progress unavailable'}</p>
          </div>
        </li>
      ))}
    </ul>
    {items.length > 4 && <button type="button" className="text-button" onClick={() => setExpanded((value) => !value)}>
      {expanded ? 'Show fewer dates' : `Show all ${items.length} dates`}
    </button>}
  </>
}

export function TeacherClassOverview({ rows, published, today, scoped, onSelect, onChecks }: {
  rows: TeacherProgressRow[]
  published: PublishedCurriculum
  today: string
  scoped: boolean
  onSelect: (selection: NavigationSelection) => void
  onChecks: () => void
}) {
  const [query, setQuery] = useState('')
  const [checkInsOnly, setCheckInsOnly] = useState(false)
  const summary = teacherProgressSummary(rows)
  const milestones = useMemo(() => teacherMilestones(rows, published, today), [rows, published, today])
  const visible = filterTeacherRows(rows, query, checkInsOnly)
  return <div className="teacher-overview">
    <section className="teacher-metric-strip" aria-label="Class learning progress">
      <div><span>Enrolled learners</span><strong>{rows.length}</strong></div>
      <div><span>Progress available</span><strong>{summary.available}/{rows.length}</strong></div>
      <div><span>{scoped ? 'Selected direct goals reached' : 'Direct objective goals reached'}</span>
        <strong>{summary.total ? `${summary.reached}/${summary.total}` : '—'}</strong>
        {summary.total > 0 && <progress value={summary.reached} max={summary.total} aria-label="Direct objective goals reached" />}</div>
      <div><span>Curriculum check-ins</span><strong>{summary.available ? summary.checkIns : '—'}</strong></div>
    </section>
    <p className="progress-note teacher-metric-note">Direct goals count learner–objective pairs with available progress in this published revision, not full curriculum mastery. Related-only and unsupported objectives are excluded. Evidence may come from other curricula.</p>
    {(summary.unavailable > 0 || summary.notAssigned > 0 || summary.otherRevision > 0) && <p className="teacher-coverage-note" role="status">
      {[
        summary.unavailable ? `${summary.unavailable} unavailable` : '',
        summary.notAssigned ? `${summary.notAssigned} not assigned` : '',
        summary.otherRevision ? `${summary.otherRevision} on another revision` : '',
      ].filter(Boolean).join(' · ')}. These records do not count as incomplete learning.
    </p>}
    <div className="teacher-overview-grid">
      <section aria-label="Learner progress and suggested check-ins">
        <div className="teacher-section-heading">
          <div><h3>Learner progress</h3><p className="progress-note">Suggested check-ins use the whole curriculum; the direct goal column follows your selection.</p></div>
        </div>
        <div className="teacher-filters">
          <label className="visually-hidden" htmlFor="teacher-learner-search">Find learner</label>
          <input id="teacher-learner-search" type="search" placeholder="Find learner" value={query} onChange={(event) => setQuery(event.target.value)} />
          <button type="button" className="secondary-button" disabled={!summary.available && !checkInsOnly} aria-pressed={checkInsOnly} onClick={() => setCheckInsOnly((value) => !value)}>
            {checkInsOnly ? 'Show all learners' : `Check-ins only (${summary.checkIns})`}
          </button>
        </div>
        <div className="class-progress-table-wrap">
          <table className="class-progress-table teacher-progress-table">
            <thead><tr><th scope="col">Learner</th><th scope="col">Direct goals</th><th scope="col">Suggested next step</th></tr></thead>
            <tbody>
              {visible.map((row) => <tr key={row.learner.learner_id}>
                <th scope="row">{row.learner.display_name}</th>
                <td>{row.metric.total ? <div className="teacher-row-progress">
                  <strong>{row.metric.reached}/{row.metric.total}</strong>
                  <progress value={row.metric.reached} max={row.metric.total} aria-label={`${row.learner.display_name} direct goals reached`} />
                </div> : '—'}</td>
                <td>{row.analysis ? <>
                  <strong className={row.analysis.intervention.priority === 'review' ? 'teacher-check-in' : undefined}>{row.analysis.intervention.label}</strong>
                  <p className="progress-note">{row.analysis.intervention.detail}</p>
                </> : row.status === 'not_assigned' ? 'Not assigned this curriculum'
                  : row.status === 'different_revision' ? 'Different curriculum revision' : 'Progress unavailable'}</td>
              </tr>)}
            </tbody>
          </table>
          {visible.length === 0 && <p className="empty-state">{checkInsOnly ? 'No matching check-ins in the available evidence.' : 'No matching learners.'}</p>}
        </div>
        <p className="progress-note">Check-ins are evidence-based suggestions for educators, not predictions or student risk labels.</p>
      </section>
      <aside className="teacher-overview-aside">
        <section>
          <h3>Upcoming milestones</h3>
          {milestones.upcoming.length ? <MilestoneList items={milestones.upcoming} onSelect={onSelect} /> :
            <p>No upcoming dates in available curriculum progress records.</p>}
          {milestones.pastOpen.length > 0 && <>
            <h4>Past targets with open direct goals</h4>
            <MilestoneList items={milestones.pastOpen} onSelect={onSelect} />
          </>}
          <p className="progress-note">Dates may differ by learner. Only verified current curriculum records contribute.</p>
        </section>
        <section>
          <h3>Assigned skill checks</h3>
          <p>Assign checks for this published curriculum revision or review verified results.</p>
          <button className="secondary-button" onClick={onChecks}>Manage skill checks</button>
        </section>
      </aside>
    </div>
  </div>
}
