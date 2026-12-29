import { useEffect, useState } from 'react'
import {
  activeJob,
  consistentRevision,
  createCurriculum,
  currentMappingSuggestions,
  extractCurriculumSource,
  generateCurriculumStage,
  hasActiveJob,
  loadCurricula,
  loadCurriculumWorkbench,
  loadExtractedText,
  saveSelectedReviews,
  saveCurriculumPrerequisites,
  saveCurriculumStructure,
  transitionCurriculum,
  updateCurriculum,
  uploadCurriculumSource,
} from '../services/curriculum'
import type {
  CurriculumMetadata,
  CurriculumRecord,
  CurriculumStatus,
  CurriculumWorkbenchData,
  CurriculumTransition,
  AuthoringObjective,
  GenerationStage,
  ProcessingJob,
  SourceWithJob,
  SelectedReview,
} from '../services/curriculum'
import { MappingEditor, PrerequisiteEditor, StructureEditor } from './CurriculumReview'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; message: string }

function messageFor(error: unknown) {
  return error instanceof Error ? error.message : 'Unable to complete curriculum request'
}

const statusLabels: Record<CurriculumStatus, string> = {
  draft: 'Draft',
  in_review: 'In review',
  approved: 'Published',
  archived: 'Archived',
}

function MetadataForm({
  initial,
  buttonLabel,
  disabled,
  onSave,
}: {
  initial?: CurriculumRecord
  buttonLabel: string
  disabled: boolean
  onSave: (metadata: CurriculumMetadata) => Promise<void>
}) {
  const [title, setTitle] = useState(initial?.title ?? '')
  const [subject, setSubject] = useState(initial?.subject ?? 'Mathematics')
  const [grade, setGrade] = useState(initial?.grade_level ?? '')
  const [description, setDescription] = useState(initial?.description ?? '')
  const [provider, setProvider] = useState(initial?.provider_name ?? '')
  const [language, setLanguage] = useState(initial?.language ?? 'en')

  return (
    <form onSubmit={(event) => {
      event.preventDefault()
      if (disabled || !title.trim() || !subject.trim() || !language.trim()) return
      void onSave({
        title: title.trim(),
        subject: subject.trim(),
        grade_level: grade.trim() || null,
        description: description.trim() || null,
        provider_name: provider.trim() || null,
        language: language.trim(),
      })
    }}>
      <label className="school-field">Title
        <input disabled={disabled} required maxLength={250} value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <div className="authoring-form-grid">
        <label className="school-field">Subject
          <input disabled={disabled} required maxLength={120} value={subject} onChange={(event) => setSubject(event.target.value)} />
        </label>
        <label className="school-field">Grade level
          <input disabled={disabled} maxLength={80} value={grade} onChange={(event) => setGrade(event.target.value)} />
        </label>
        <label className="school-field">Provider
          <input disabled={disabled} maxLength={250} value={provider} onChange={(event) => setProvider(event.target.value)} />
        </label>
        <label className="school-field">Language
          <input disabled={disabled} required maxLength={35} value={language} onChange={(event) => setLanguage(event.target.value)} />
        </label>
      </div>
      <label className="school-field">Description
        <textarea disabled={disabled} rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
      </label>
      <button type="submit" className="primary-button" disabled={disabled || !title.trim() || !subject.trim() || !language.trim()}>
        {buttonLabel}
      </button>
    </form>
  )
}

function JobStatus({ job }: { job: ProcessingJob | null }) {
  if (!job) return <p>Not started</p>
  return (
    <div className="authoring-job">
      <p role={activeJob(job) ? 'status' : undefined}>
        {job.status === 'pending' ? 'Queued' : job.status === 'running' ? 'Processing…'
          : job.status === 'succeeded' ? 'Completed' : 'Failed'}
      </p>
      {job.status === 'failed' && (
        <p role="alert" className="error-message">
          {job.error_code && `${job.error_code}: `}{job.error_message ?? 'Processing did not complete.'}
        </p>
      )}
    </div>
  )
}

function SourceRow({
  curriculumId,
  entry,
  disabled,
  canEdit,
  onExtract,
}: {
  curriculumId: string
  entry: SourceWithJob
  disabled: boolean
  canEdit: boolean
  onExtract: () => void
}) {
  const { source, job } = entry
  const [text, setText] = useState<string | null>(null)
  const [previewBusy, setPreviewBusy] = useState(false)
  const [previewError, setPreviewError] = useState('')

  async function preview() {
    if (text !== null) { setText(null); return }
    setPreviewBusy(true)
    setPreviewError('')
    try {
      const result = await loadExtractedText(curriculumId, source.source_id)
      setText(result.extracted_text)
    } catch (error: unknown) {
      setPreviewError(messageFor(error))
    } finally {
      setPreviewBusy(false)
    }
  }

  return (
    <li className="authoring-source">
      <div className="authoring-row">
        <div>
          <strong>{source.original_filename}</strong>
          <p>{Math.max(1, Math.ceil(source.file_size_bytes / 1024))} KB · {
            source.extraction_status === 'extracted' ? 'Extracted'
              : activeJob(job) ? 'Extracting'
                : source.extraction_status === 'failed' ? 'Extraction failed' : 'Not extracted'
          }</p>
        </div>
        <div className="authoring-actions">
          {canEdit && source.extraction_status !== 'extracted' && (
            <button className="secondary-button" disabled={disabled} onClick={onExtract}>
              {source.extraction_status === 'failed' ? 'Retry extraction' : 'Extract text'}
            </button>
          )}
          {source.extraction_status === 'extracted' && (
            <button className="secondary-button" disabled={previewBusy} onClick={() => void preview()}>
              {previewBusy ? 'Loading…' : text === null ? 'View extracted text' : 'Hide text'}
            </button>
          )}
        </div>
      </div>
      {job && <JobStatus job={job} />}
      {source.extraction_error && !job?.error_message && (
        <p role="alert" className="error-message">{source.extraction_error}</p>
      )}
      {previewError && <p role="alert" className="error-message">{previewError}</p>}
      {text !== null && <pre className="source-preview">{text}</pre>}
    </li>
  )
}

function CurriculumWorkbench({
  curriculumId,
  onBack,
}: {
  curriculumId: string
  onBack: () => void
}) {
  const [state, setState] = useState<LoadState<CurriculumWorkbenchData>>({ status: 'loading' })
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [reviewView, setReviewView] = useState<'structure' | 'prerequisites' | 'mappings' | null>(null)
  const [prerequisitesReviewedRevision, setPrerequisitesReviewedRevision] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined

    async function load() {
      try {
        const data = await loadCurriculumWorkbench(curriculumId)
        if (cancelled) return
        setState({ status: 'ready', data })
        if (hasActiveJob(data) || !consistentRevision(data)) {
          timer = setTimeout(() => { void load() }, 3000)
        }
      } catch (error: unknown) {
        if (!cancelled) setState({ status: 'error', message: messageFor(error) })
      }
    }

    void load()
    return () => {
      cancelled = true
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [curriculumId, refreshKey])

  function refresh() {
    setState({ status: 'loading' })
    setRefreshKey((value) => value + 1)
  }

  async function mutate(operation: () => Promise<unknown>) {
    if (busy) return
    setBusy(true)
    setActionError('')
    try {
      await operation()
      refresh()
    } catch (error: unknown) {
      setActionError(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  if (state.status !== 'ready') {
    return (
      <section>
        <button className="text-button" onClick={onBack}>← Curricula</button>
        {state.status === 'loading' && <p role="status">Loading curriculum…</p>}
        {state.status === 'error' && (
          <>
            <p className="error-message" role="alert">{state.message}</p>
            <button className="secondary-button" onClick={refresh}>Retry</button>
          </>
        )}
      </section>
    )
  }

  const data = state.data
  const { curriculum, structure, sources, prerequisites, mappings, readiness, jobs } = data
  const isDraft = curriculum.status === 'draft'
  const processing = hasActiveJob(data)
  const revision = curriculum.draft_revision
  const consistent = consistentRevision(data)
  const disabled = busy || processing || !consistent
  const allExtracted = sources.length > 0 && sources.every(({ source }) => source.extraction_status === 'extracted')
  const objectives = structure.units.flatMap((unit) => unit.topics.flatMap((topic) => topic.objectives))
  const titleById: Record<string, string> = {}
  for (const objective of objectives) {
    if (objective.objective_id !== null) titleById[objective.objective_id] = objective.title
  }
  const reviewedMappings = mappings.objectives.some((objective) => objective.mappings.length > 0 || objective.resolution_status !== 'pending')
  const savedObjectives = objectives.filter((objective): objective is AuthoringObjective & { objective_id: string } =>
    objective.objective_id !== null,
  )
  const lockedObjectiveIds = new Set([
    ...mappings.objectives.filter((objective) => objective.mappings.length > 0).map((objective) => objective.objective_id),
    ...prerequisites.prerequisites.flatMap((prerequisite) => [prerequisite.objective_id, prerequisite.prerequisite_objective_id]),
  ])

  function lifecycle(transition: CurriculumTransition) {
    if (disabled) return
    if (transition === 'approve' && (!readiness.ready || prerequisitesReviewedRevision !== revision)) return
    if (transition === 'submit-for-review' && !readiness.ready) return
    if (transition === 'approve' && !window.confirm('Publish this reviewed curriculum? Its content will become immutable.')) return
    if (transition === 'archive' && !window.confirm('Archive this published curriculum without deleting its history?')) return
    void mutate(async () => {
      await transitionCurriculum(curriculumId, revision, transition)
      setPrerequisitesReviewedRevision(null)
    })
  }

  async function saveReviews(reviews: SelectedReview[]) {
    await mutate(async () => {
      const result = await saveSelectedReviews(curriculumId, revision, reviews)
      if (result.status === 'failed') {
        if (result.saved > 0) {
          setReviewView(null)
          refresh()
        }
        throw new Error(`Saved ${result.saved} of ${reviews.length} selected reviews. ${messageFor(result.error)}`)
      }
      setReviewView(null)
    })
  }

  if (reviewView && isDraft) {
    return (
      <section>
        <button className="text-button" disabled={busy} onClick={() => {
          if (window.confirm('Return to curriculum? Unsaved review changes will be discarded.')) {
            setReviewView(null)
            setActionError('')
          }
        }}>← Curriculum</button>
        <div className="page-heading">
          <h1>{curriculum.title}</h1>
          <p>Draft · Revision {revision}</p>
        </div>
        {actionError && <p role="alert" className="error-message">{actionError}</p>}
        {busy && <p role="status">Saving review…</p>}
        <article className="curriculum-panel">
          <h3>{reviewView === 'structure' ? 'Edit curriculum structure' : reviewView === 'prerequisites' ? 'Review prerequisites' : 'Review skill mappings'}</h3>
          {reviewView === 'structure' && <StructureEditor key={revision} units={structure.units}
            lockedObjectiveIds={lockedObjectiveIds} disabled={disabled}
            onSave={(units) => void mutate(async () => {
              await saveCurriculumStructure(curriculumId, revision, units)
              setReviewView(null)
            })} />}
          {reviewView === 'prerequisites' && <PrerequisiteEditor key={revision} objectives={savedObjectives}
            prerequisites={prerequisites.prerequisites} disabled={disabled}
            onSave={(relationships) => void mutate(async () => {
              await saveCurriculumPrerequisites(curriculumId, revision, relationships)
              setReviewView(null)
            })} />}
          {reviewView === 'mappings' && <MappingEditor key={revision} objectives={savedObjectives}
            mappings={mappings.objectives} suggestions={currentMappingSuggestions(data)} disabled={disabled}
            onSave={(reviews) => void saveReviews(reviews)} />}
        </article>
      </section>
    )
  }

  function generate(stage: GenerationStage, existing: boolean) {
    if (!isDraft || disabled) return
    if (existing && !window.confirm('Regenerate this stage? Existing draft content may be replaced. Reviewed dependencies are protected by the service.')) return
    void mutate(() => generateCurriculumStage(curriculumId, revision, stage, existing))
  }

  const stages: { stage: GenerationStage; title: string; allowed: boolean; existing: boolean }[] = [
    { stage: 'structure', title: 'Curriculum structure', allowed: allExtracted, existing: structure.units.length > 0 },
    { stage: 'prerequisites', title: 'Prerequisites', allowed: objectives.length > 0, existing: prerequisites.prerequisites.length > 0 },
    { stage: 'skill-mappings', title: 'Canonical skill mappings', allowed: objectives.length > 0, existing: reviewedMappings },
  ]

  return (
    <section>
      <button className="text-button" onClick={onBack}>← Curricula</button>
      <div className="authoring-row page-heading">
        <div>
          <h1>{curriculum.title}</h1>
          <p>{statusLabels[curriculum.status]} · Revision {revision} · {curriculum.subject}</p>
        </div>
        <button className="secondary-button" disabled={busy} onClick={refresh}>Refresh</button>
      </div>

      {processing && <p role="status">Processing is active. Status refreshes automatically.</p>}
      {!consistent && <p role="status">Refreshing the curriculum revision…</p>}
      {!isDraft && <p>This curriculum is read-only in its current lifecycle state.</p>}
      {actionError && <p role="alert" className="error-message">{actionError}</p>}

      {isDraft && (
        <details className="curriculum-panel">
          <summary className="authoring-summary">Edit curriculum details</summary>
          <MetadataForm
            key={revision}
            initial={curriculum}
            buttonLabel="Save details"
            disabled={disabled}
            onSave={(metadata) => mutate(() => updateCurriculum(curriculumId, revision, metadata))}
          />
        </details>
      )}

      <article className="curriculum-panel">
        <h3>Source documents</h3>
        {isDraft && (
          <form onSubmit={(event) => {
            event.preventDefault()
            if (!file || disabled) return
            const selected = file
            void mutate(async () => {
              await uploadCurriculumSource(curriculumId, revision, selected)
              setFile(null)
            })
          }}>
            <label className="school-field">
              Upload syllabus (PDF, Markdown or TXT)
              <input disabled={disabled} type="file" accept=".pdf,.md,.txt" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
            </label>
            <button className="primary-button" type="submit" disabled={!file || disabled}>Upload document</button>
          </form>
        )}
        {sources.length === 0 ? <p>No documents uploaded.</p> : (
          <ul className="authoring-source-list">
            {sources.map((entry) => (
              <SourceRow key={entry.source.source_id} curriculumId={curriculumId} entry={entry}
                canEdit={isDraft} disabled={disabled}
                onExtract={() => void mutate(() => extractCurriculumSource(curriculumId, entry.source.source_id, revision))}
              />
            ))}
          </ul>
        )}
      </article>

      <article className="curriculum-panel">
        <h3>AI-assisted generation</h3>
        <p>Generation produces proposals for human review, not automatic publication.</p>
        {stages.map(({ stage, title, allowed, existing }) => (
          <div className="authoring-stage" key={stage}>
            <div className="authoring-row">
              <div>
                <strong>{title}</strong>
                <JobStatus job={jobs[stage]} />
              </div>
              {isDraft && (
                <button className="secondary-button" disabled={disabled || !allowed}
                  onClick={() => generate(stage, existing)}>
                  {existing ? 'Regenerate' : jobs[stage]?.status === 'failed' ? 'Retry' : 'Generate'}
                </button>
              )}
            </div>
          </div>
        ))}
      </article>

      <article className="curriculum-panel">
        <div className="authoring-row">
          <h3>Curriculum structure</h3>
          {isDraft && <button className="secondary-button" disabled={disabled}
            onClick={() => { setActionError(''); setReviewView('structure') }}>Edit structure</button>}
        </div>
        <p>{structure.units.length} units · {objectives.length} learning objectives</p>
        {structure.units.map((unit, unitIndex) => (
          <details key={unit.unit_id ?? unitIndex} className="curriculum-unit">
            <summary>{unit.title}</summary>
            {unit.description && <p>{unit.description}</p>}
            {unit.topics.map((topic, topicIndex) => (
              <div className="authoring-topic" key={topic.topic_id ?? topicIndex}>
                <h4>{topic.title}</h4>
                {topic.description && <p>{topic.description}</p>}
                {topic.objectives.map((objective, index) => (
                  <div className="authoring-objective" key={objective.objective_id ?? index}>
                    <strong>{objective.title}</strong>
                    <p>{objective.description}</p>
                    <ul>{objective.success_criteria.map((criterion, criterionIndex) => <li key={criterionIndex}>{criterion}</li>)}</ul>
                    <p className="progress-note">{objective.source_references.length} source references</p>
                  </div>
                ))}
              </div>
            ))}
          </details>
        ))}
      </article>

      <details className="curriculum-panel">
        <summary className="authoring-summary">Prerequisites ({prerequisites.prerequisites.length})</summary>
        {isDraft && <button className="secondary-button review-actions" disabled={disabled || savedObjectives.length === 0}
          onClick={() => { setActionError(''); setReviewView('prerequisites') }}>Review prerequisites</button>}
        {prerequisites.prerequisites.length === 0 && <p>No prerequisite relationships recorded.</p>}
        {prerequisites.prerequisites.map((item) => (
          <div className="authoring-objective" key={item.prerequisite_id}>
            <strong>{titleById[item.prerequisite_objective_id] ?? item.prerequisite_objective_id} → {titleById[item.objective_id] ?? item.objective_id}</strong>
            <p>{item.dependency_type} · {item.provenance_type}</p>
            <p>{item.rationale}</p>
          </div>
        ))}
      </details>

      <details className="curriculum-panel">
        <summary className="authoring-summary">Canonical skill mappings ({mappings.objectives.length} objectives)</summary>
        {isDraft && <button className="secondary-button review-actions" disabled={disabled || mappings.objectives.length === 0}
          onClick={() => { setActionError(''); setReviewView('mappings') }}>Review skill mappings</button>}
        {mappings.objectives.map((objective) => (
          <div className="authoring-objective" key={objective.objective_id}>
            <strong>{objective.title}</strong>
            <p>{objective.resolution_status}{objective.reviewed_at ? ' · Reviewed' : ' · Not reviewed'}</p>
            {objective.resolution_rationale && <p>{objective.resolution_rationale}</p>}
            {objective.mappings.map((mapping) => (
              <div className="authoring-mapping" key={mapping.mapping_id}>
                <strong>{mapping.skill_code} — {mapping.skill_name}</strong>
                <p>{mapping.alignment_type} · {mapping.review_status}</p>
                <p>{mapping.rationale}</p>
              </div>
            ))}
          </div>
        ))}
      </details>

      {(isDraft || curriculum.status === 'in_review') && (
        <article className="curriculum-panel">
          <h3>Publication readiness</h3>
          {readiness.ready ? <p className="criterion-attained">Ready for review or publication.</p> : (
            <ul className="authoring-issues">
              {readiness.issues.map((issue) => (
                <li key={issue.code}>
                  {issue.message} {issue.objective_ids.length > 0 && `(${issue.objective_ids.length} objectives)`}
                </li>
              ))}
            </ul>
          )}
          {isDraft ? (
            <button className="primary-button review-actions" disabled={disabled || !readiness.ready}
              onClick={() => lifecycle('submit-for-review')}>Submit for review</button>
          ) : (
            <>
              <label className="review-check">
                <input type="checkbox" disabled={disabled} checked={prerequisitesReviewedRevision === revision}
                  onChange={(event) => setPrerequisitesReviewedRevision(event.target.checked ? revision : null)} />
                I have reviewed the prerequisite graph and confirm this curriculum is ready for publication.
              </label>
              <div className="authoring-actions review-actions">
                <button className="secondary-button" disabled={disabled} onClick={() => lifecycle('return-to-draft')}>Return to draft</button>
                <button className="primary-button" disabled={disabled || !readiness.ready || prerequisitesReviewedRevision !== revision}
                  onClick={() => lifecycle('approve')}>Publish curriculum</button>
              </div>
            </>
          )}
        </article>
      )}
      {curriculum.status === 'approved' && (
        <article className="curriculum-panel">
          <h3>Published curriculum</h3>
          <p>This revision is immutable. Archiving retains its history.</p>
          <button className="secondary-button review-actions" disabled={disabled}
            onClick={() => lifecycle('archive')}>Archive curriculum</button>
        </article>
      )}
    </section>
  )
}

export default function CurriculumManager() {
  const [state, setState] = useState<LoadState<{
    items: CurriculumRecord[]; total: number; limit: number; offset: number
  }>>({ status: 'loading' })
  const [selected, setSelected] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<CurriculumStatus | ''>('')
  const [offset, setOffset] = useState(0)
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    if (selected) return
    let cancelled = false
    loadCurricula(offset, statusFilter || undefined)
      .then((data) => { if (!cancelled) setState({ status: 'ready', data }) })
      .catch((error: unknown) => { if (!cancelled) setState({ status: 'error', message: messageFor(error) }) })
    return () => { cancelled = true }
  }, [offset, statusFilter, refreshKey, selected])

  function refresh() {
    setState({ status: 'loading' })
    setRefreshKey((value) => value + 1)
  }

  async function createDraft(metadata: CurriculumMetadata) {
    if (busy) return
    setBusy(true)
    setActionError('')
    try {
      const created = await createCurriculum(metadata)
      setSelected(created.curriculum_id)
    } catch (error: unknown) {
      setActionError(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  if (selected) return <CurriculumWorkbench key={selected} curriculumId={selected} onBack={() => {
    setSelected(null)
    refresh()
  }} />

  return (
    <section>
      <div className="page-heading">
        <h1>Curriculum management</h1>
        <p>Manage curricula owned by your account, from source documents to reviewed drafts.</p>
      </div>

      <details className="curriculum-panel">
        <summary className="authoring-summary">Create curriculum</summary>
        <MetadataForm disabled={busy} buttonLabel="Create draft" onSave={createDraft} />
        {actionError && <p role="alert" className="error-message">{actionError}</p>}
      </details>

      <div className="workspace-section">
        <div className="authoring-row">
          <h2>My curricula</h2>
          <label className="school-field">Status
            <select value={statusFilter} onChange={(event) => {
              setState({ status: 'loading' })
              setStatusFilter(event.target.value as CurriculumStatus | '')
              setOffset(0)
            }}>
              <option value="">All</option>
              {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </div>

        {state.status === 'loading' && <p role="status">Loading curricula…</p>}
        {state.status === 'error' && (
          <>
            <p role="alert" className="error-message">{state.message}</p>
            <button className="secondary-button" onClick={refresh}>Retry</button>
          </>
        )}
        {state.status === 'ready' && (
          <>
            {state.data.items.length === 0 ? <p>No curricula in this view.</p> : (
              <ul className="learner-list">
                {state.data.items.map((curriculum) => (
                  <li key={curriculum.curriculum_id}>
                    <button className="learner-row browse-row" onClick={() => setSelected(curriculum.curriculum_id)}>
                      <span className="learner-details">
                        <span className="row-title">{curriculum.title}</span>
                        <span className="row-subtitle">{curriculum.subject} · Revision {curriculum.draft_revision}</span>
                      </span>
                      <span className="learner-status">{statusLabels[curriculum.status]}</span>
                      <span aria-hidden="true">›</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {state.data.total > state.data.limit && (
              <div className="question-pagination">
                <button className="secondary-button" disabled={offset === 0} onClick={() => {
                  setState({ status: 'loading' })
                  setOffset(Math.max(0, offset - state.data.limit))
                }}>Previous</button>
                <button className="secondary-button" disabled={offset + state.data.limit >= state.data.total} onClick={() => {
                  setState({ status: 'loading' })
                  setOffset(offset + state.data.limit)
                }}>Next</button>
              </div>
            )}
          </>
        )}
      </div>
    </section>
  )
}
