import { useEffect, useState } from 'react'
import {
  assignClassCurriculum,
  loadAssociatedCurricula,
  loadPublishedCurriculum,
  loadSchoolContext,
  saveUnitMilestones,
} from '../services/api'
import type {
  ClassAssignmentScope,
  ClassLearner,
  CurriculumAssociation,
  CurriculumEntry,
  CurriculumUnit,
  PublishedCurriculum,
  UnitMilestone,
} from '../services/api'
import { loadCurricula } from '../services/curriculum'
import type { CurriculumRecord } from '../services/curriculum'

function messageFor(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete request'
}

async function loadPublishedCurricula() {
  const curricula: CurriculumRecord[] = []
  let offset = 0
  while (true) {
    const page = await loadCurricula(offset, 'approved')
    curricula.push(...page.items)
    offset += page.items.length
    if (offset >= page.total || page.items.length === 0) return curricula
  }
}

type MilestoneDates = Record<string, string>

function milestonePayload(units: CurriculumUnit[], dates: MilestoneDates): UnitMilestone[] {
  return units.flatMap((unit) => dates[unit.unit_id]
    ? [{ unit_id: unit.unit_id, target_date: dates[unit.unit_id] }]
    : [])
}

function MilestoneFields({
  units, dates, onChange, startDate, endDate, disabled,
}: {
  units: CurriculumUnit[]
  dates: MilestoneDates
  onChange: (dates: MilestoneDates) => void
  startDate?: string | null
  endDate?: string | null
  disabled: boolean
}) {
  return (
    <>
      <p className="progress-note">Leave a date blank for no milestone on that unit.</p>
      {units.map((unit) => (
        <label key={unit.unit_id} className="school-field">
          {unit.title}
          <input type="date" value={dates[unit.unit_id] ?? ''} disabled={disabled}
            min={startDate || undefined} max={endDate || undefined}
            onChange={(event) => onChange({ ...dates, [unit.unit_id]: event.target.value })} />
        </label>
      ))}
    </>
  )
}

function ExistingMilestoneEditor({
  scope, learnerId, association, published, disabled, onSaved,
}: {
  scope: ClassAssignmentScope
  learnerId: string
  association: CurriculumAssociation
  published: PublishedCurriculum
  disabled: boolean
  onSaved: (association: CurriculumAssociation) => void
}) {
  const [dates, setDates] = useState<MilestoneDates>(() => Object.fromEntries(
    (association.unit_milestones ?? []).map((item) => [item.unit_id, item.target_date]),
  ))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  async function save() {
    if (busy || disabled) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await saveUnitMilestones(
        scope, learnerId, association, milestonePayload(published.structure.units, dates),
      )
      onSaved(result)
      setMessage('Unit milestones saved.')
    } catch (error: unknown) {
      setError(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <details>
      <summary>Unit milestones ({association.unit_milestones?.length ?? 0})</summary>
      <form onSubmit={(event) => { event.preventDefault(); void save() }}>
        <MilestoneFields units={published.structure.units} dates={dates} onChange={setDates}
          disabled={busy || disabled} startDate={association.start_date} endDate={association.end_date} />
        <button type="submit" className="secondary-button" disabled={busy || disabled}>
          {busy ? 'Saving…' : 'Save milestones'}
        </button>
        {error && <p role="alert" className="error-message">{error}</p>}
        {message && <p role="status">{message}</p>}
      </form>
    </details>
  )
}

export function ClassCurriculumAssignments({
  scope,
  learners,
  onChange,
}: {
  scope: ClassAssignmentScope
  learners: ClassLearner[]
  onChange?: () => void
}) {
  const { schoolId, classId, role } = scope
  const [curricula, setCurricula] = useState<CurriculumRecord[] | null>(null)
  const [curriculumError, setCurriculumError] = useState('')
  const [learnerId, setLearnerId] = useState('')
  const [curriculumId, setCurriculumId] = useState('')
  const [publication, setPublication] = useState<PublishedCurriculum | null>(null)
  const [publicationError, setPublicationError] = useState('')
  const [milestoneDates, setMilestoneDates] = useState<MilestoneDates>({})
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [errors, setErrors] = useState<string[]>([])
  const [entries, setEntries] = useState<CurriculumEntry[] | null>(null)
  const [entryError, setEntryError] = useState('')
  const [revision, setRevision] = useState(0)

  const selectedLearner = learners.find((learner) => learner.learner_id === learnerId)
  const targets = learnerId === '' ? learners : selectedLearner ? [selectedLearner] : []

  useEffect(() => {
    let cancelled = false
    loadPublishedCurricula()
      .then((data) => { if (!cancelled) setCurricula(data) })
      .catch((error: unknown) => { if (!cancelled) setCurriculumError(messageFor(error)) })
    return () => { cancelled = true }
  }, [schoolId, classId, role])

  useEffect(() => {
    if (!curriculumId) return
    let cancelled = false
    loadPublishedCurriculum(curriculumId)
      .then((data) => { if (!cancelled) setPublication(data) })
      .catch((error: unknown) => { if (!cancelled) setPublicationError(messageFor(error)) })
    return () => { cancelled = true }
  }, [curriculumId])

  useEffect(() => {
    if (!learnerId) return
    let cancelled = false
    const currentScope = { schoolId, classId, role }
    loadSchoolContext(currentScope, learnerId)
      .then((context) => context
        ? loadAssociatedCurricula(learnerId, context.context_id, currentScope)
        : [])
      .then((data) => { if (!cancelled) setEntries(data) })
      .catch((error: unknown) => { if (!cancelled) setEntryError(messageFor(error)) })
    return () => { cancelled = true }
  }, [learnerId, schoolId, classId, role, revision])

  async function assign() {
    if (busy || !curriculumId || !publication || targets.length === 0) return
    if (startDate && endDate && startDate > endDate) {
      setErrors(['Target completion cannot be before the start date.'])
      return
    }
    if (!window.confirm(`Assign this published curriculum to ${targets.length} learner(s)?`)) return
    setBusy(true)
    setMessage('')
    setErrors([])
    let assigned = 0
    const failures: string[] = []
    try {
      for (const learner of targets) {
        try {
          await assignClassCurriculum(
            scope, learner.learner_id, curriculumId, startDate, endDate,
            milestonePayload(publication.structure.units, milestoneDates),
          )
          assigned += 1
        } catch (error: unknown) {
          failures.push(`${learner.display_name}: ${messageFor(error)}`)
        }
      }
      setMessage(`Assigned to ${assigned} of ${targets.length} learner(s).`)
      setErrors(failures)
      setEntries(null)
      setEntryError('')
      setRevision((value) => value + 1)
      if (assigned > 0) onChange?.()
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="curriculum-panel school-management-panel">
      <h3>Curriculum assignments</h3>
      {learners.length === 0 ? <p>Enroll learners before assigning a curriculum.</p> : (
        <form onSubmit={(event) => { event.preventDefault(); void assign() }}>
          <label className="school-field">
            Assign to
            <select disabled={busy} value={learnerId} onChange={(event) => {
              setLearnerId(event.target.value)
              setEntries(null)
              setEntryError('')
              setMessage('')
              setErrors([])
            }}>
              <option value="">All enrolled learners ({learners.length})</option>
              {learners.map((learner) => (
                <option key={learner.learner_id} value={learner.learner_id}>{learner.display_name}</option>
              ))}
            </select>
          </label>
          <label className="school-field">
            Published curriculum
            <select disabled={busy || !curricula?.length} value={curriculumId} required
              onChange={(event) => {
                setCurriculumId(event.target.value)
                setPublication(null)
                setPublicationError('')
                setMilestoneDates({})
              }}>
              <option value="">{curricula === null ? 'Loading curricula…' : 'Choose a curriculum'}</option>
              {curricula?.map((curriculum) => (
                <option key={curriculum.curriculum_id} value={curriculum.curriculum_id}>
                  {curriculum.title}
                </option>
              ))}
            </select>
          </label>
          {curriculumError && <p role="alert" className="error-message">{curriculumError}</p>}
          {curricula?.length === 0 && <p>Publish a curriculum in this account first.</p>}
          <label className="school-field">
            Start date (optional)
            <input type="date" value={startDate} disabled={busy}
              onChange={(event) => setStartDate(event.target.value)} />
          </label>
          <label className="school-field">
            Target completion (optional)
            <input type="date" value={endDate} min={startDate || undefined} disabled={busy}
              onChange={(event) => setEndDate(event.target.value)} />
          </label>
          {curriculumId && (publicationError ? (
            <p role="alert" className="error-message">{publicationError}</p>
          ) : publication ? (
            <details>
              <summary>Set unit milestones (optional)</summary>
              <MilestoneFields units={publication.structure.units} dates={milestoneDates}
                onChange={setMilestoneDates} disabled={busy} startDate={startDate} endDate={endDate} />
            </details>
          ) : <p role="status">Loading curriculum units…</p>)}
          <button type="submit" className="primary-button"
            disabled={busy || !publication || !targets.length}>
            {busy ? 'Assigning…' : 'Assign curriculum'}
          </button>
        </form>
      )}
      {message && <p role="status">{message}</p>}
      {errors.length > 0 && (
        <ul role="alert" className="error-message">{errors.map((error, index) => <li key={index}>{error}</li>)}</ul>
      )}
      {selectedLearner && (
        <div className="workspace-section">
          <h4>Assigned to {selectedLearner.display_name}</h4>
          {entryError ? <p role="alert" className="error-message">{entryError}</p> : entries === null ? (
            <p>Loading assignments…</p>
          ) : entries.length === 0 ? <p>No curricula assigned to this learner in this class.</p> : (
            <ul>
              {entries.map(({ association, published, error }) => (
                <li key={association.curriculum_association_id}>
                  {published?.curriculum.title ?? `Curriculum unavailable: ${error}`}
                  {' · '}{association.status}
                  {association.start_date && ` · Starts ${association.start_date}`}
                  {association.end_date && ` · Target ${association.end_date}`}
                  {published && association.status === 'active' && (
                    <ExistingMilestoneEditor
                      key={`${learnerId}-${association.curriculum_association_id}`}
                      scope={scope}
                      learnerId={learnerId}
                      association={association}
                      published={published}
                      disabled={busy}
                      onSaved={(updated) => {
                        setEntries((current) => current?.map((entry) =>
                          entry.association.curriculum_association_id === updated.curriculum_association_id
                            ? { ...entry, association: updated }
                            : entry,
                        ) ?? null)
                        onChange?.()
                      }}
                    />
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </article>
  )
}
