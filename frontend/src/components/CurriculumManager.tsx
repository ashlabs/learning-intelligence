import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { authoringStep, curriculumWorkflow, issueStep, uploadAndQueueExtraction } from '../services/curriculumWorkflow'
import type { AuthoringStep } from '../services/curriculumWorkflow'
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
      </div>
      <details className="authoring-optional-fields" open={Boolean(initial)}>
        <summary>Additional details</summary>
        <div className="authoring-form-grid">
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
      </details>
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
  const [notice, setNotice] = useState('')
  const { parts, go } = useWorkspaceNavigation()
  const activePath = parts[3]
  const reviewView = activePath === 'structure' || activePath === 'prerequisites' || activePath === 'mappings' ? activePath : null
  useEffect(() => { if (activePath !== 'sources') setFile(null) }, [activePath])
  const editorStep: AuthoringStep = reviewView === 'prerequisites' ? 'dependencies' : reviewView === 'mappings' ? 'alignment' : 'outline'
  function openStep(step?: AuthoringStep | 'details') {
    go(['curricula', curriculumId, 'edit', ...(step ? [step] : [])])
  }
  function setReviewView(view: 'structure' | 'prerequisites' | 'mappings') {
    setActionError('')
    setNotice('')
    go(['curricula', curriculumId, 'edit', view])
  }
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

  useEffect(() => {
    if (state.status !== 'ready' || activePath || !consistentRevision(state.data)) return
    const recommended = curriculumWorkflow(state.data).recommended
    go(['curricula', curriculumId, 'edit', recommended], '', true)
  }, [state, activePath, curriculumId, go])

  function refresh() {
    setState({ status: 'loading' })
    setRefreshKey((value) => value + 1)
  }

  async function mutate(operation: () => Promise<unknown>) {
    if (busy) return
    setBusy(true)
    setActionError('')
    setNotice('')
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
  const workflow = curriculumWorkflow(data)
  const { allExtracted } = workflow
  const objectives = structure.units.flatMap((unit) => unit.topics.flatMap((topic) => topic.objectives))
  const titleById: Record<string, string> = {}
  for (const objective of objectives) {
    if (objective.objective_id !== null) titleById[objective.objective_id] = objective.title
  }
  const reviewedMappings = mappings.objectives.some((objective) => objective.mappings.length > 0 || objective.resolution_status !== 'pending' || Boolean(objective.ai_suggestion))
  const savedObjectives = objectives.filter((objective): objective is AuthoringObjective & { objective_id: string } =>
    objective.objective_id !== null,
  )
  const lockedObjectiveIds = new Set([
    ...mappings.objectives.filter((objective) => objective.mappings.length > 0).map((objective) => objective.objective_id),
    ...prerequisites.prerequisites.flatMap((prerequisite) => [prerequisite.objective_id, prerequisite.prerequisite_objective_id]),
  ])

  function lifecycle(transition: CurriculumTransition) {
    if (disabled) return
    if (transition === 'approve' && (!workflow.canPublish || prerequisitesReviewedRevision !== revision)) return
    if (transition === 'submit-for-review' && !workflow.canSubmit) return
    if (transition === 'approve' && !window.confirm('Publish this reviewed curriculum? Its content will become immutable.')) return
    if (transition === 'archive' && !window.confirm('Archive this published curriculum without deleting its history?')) return
    void mutate(async () => {
      await transitionCurriculum(curriculumId, revision, transition)
      setPrerequisitesReviewedRevision(null)
      if (transition === 'return-to-draft') openStep()
    })
  }

  async function saveReviews(reviews: SelectedReview[]) {
    await mutate(async () => {
      const result = await saveSelectedReviews(curriculumId, revision, reviews)
      if (result.status === 'failed') {
        if (result.saved > 0) refresh()
        throw new Error(`Saved ${result.saved} of ${reviews.length} selected reviews. ${messageFor(result.error)}`)
      }
      setNotice(`Saved ${result.saved} objective review${result.saved === 1 ? '' : 's'}.`)
    })
  }

  if (reviewView && !isDraft) return <section>
    <p role="alert" className="error-message">This review is only available on a draft curriculum.</p>
    <button className="text-button" onClick={() => openStep(editorStep)}>Return to curriculum</button>
  </section>
  if (reviewView && isDraft) {
    return (
      <section>
        <button className="text-button" disabled={busy} onClick={() => {
          if (window.confirm('Return to the workflow? Unsaved review changes will be discarded.')) {
            openStep(editorStep)
            setActionError('')
          }
        }}>← {editorStep === 'outline' ? 'Structure' : editorStep === 'dependencies' ? 'Prerequisites' : 'Skill alignment'}</button>
        <div className="page-heading">
          <h1>{curriculum.title}</h1>
          <p>Draft · Revision {revision}</p>
        </div>
        {notice && <p role="status" className="authoring-notice">{notice}</p>}
        {actionError && <p role="alert" className="error-message">{actionError}</p>}
        {busy && <p role="status">Saving review…</p>}
        {reviewView === 'mappings' && workflow.reviewComplete && <div className="authoring-next"><p>All objective reviews are recorded.</p><button className="primary-button" onClick={() => openStep('publish')}>Continue to publication</button></div>}
        <article className="curriculum-panel">
          <h2>{reviewView === 'structure' ? 'Edit curriculum structure' : reviewView === 'prerequisites' ? 'Review prerequisites' : 'Review skill mappings'}</h2>
          {reviewView === 'structure' && <StructureEditor key={revision} units={structure.units}
            lockedObjectiveIds={lockedObjectiveIds} disabled={disabled}
            onSave={(units) => void mutate(async () => {
              await saveCurriculumStructure(curriculumId, revision, units)
              openStep(editorStep)
            })} />}
          {reviewView === 'prerequisites' && <PrerequisiteEditor key={revision} objectives={savedObjectives}
            prerequisites={prerequisites.prerequisites} disabled={disabled}
            onSave={(relationships) => void mutate(async () => {
              await saveCurriculumPrerequisites(curriculumId, revision, relationships)
              openStep(editorStep)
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


  const step = authoringStep(activePath) ?? workflow.recommended
  const structureExists = structure.units.length > 0
  const prerequisitesExist = prerequisites.prerequisites.length > 0
  const mappingExists = reviewedMappings
  const canReview = savedObjectives.length > 0
  const mappingRecommendations = currentMappingSuggestions(data)
  const canUseGeneration = isDraft && !disabled

  function generationButton(stage: GenerationStage, existing: boolean, allowed: boolean, label: string, primary = false) {
    return isDraft && <button type="button" className={primary ? 'primary-button' : 'secondary-button'}
      disabled={!canUseGeneration || !allowed} onClick={() => generate(stage, existing)}>
      {existing ? 'Regenerate ' + label : jobs[stage]?.status === 'failed' ? 'Retry ' + label : 'Generate ' + label}
    </button>
  }

  function nextButton(next: AuthoringStep, label: string, unavailable = false, primary = true) {
    return <button className={primary ? 'primary-button' : 'secondary-button'} type="button" disabled={busy || unavailable} onClick={() => openStep(next)}>{label}</button>
  }

  function uploadAndExtract(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || disabled || !isDraft) return
    const selected = file
    void mutate(async () => {
      const result = await uploadAndQueueExtraction(
        () => uploadCurriculumSource(curriculumId, revision, selected),
        (sourceId, uploadedRevision) => extractCurriculumSource(curriculumId, sourceId, uploadedRevision),
      )
      setFile(null)
      if (result.status === 'queue_failed') {
        refresh()
        throw new Error('Document uploaded, but extraction could not be queued. Use Extract text or Retry extraction on the document. ' + messageFor(result.error))
      }
      setNotice(result.status === 'queued' ? 'Document uploaded. Text extraction has been queued.' : 'Document uploaded.')
    })
  }

  const graph = <>
    {prerequisites.prerequisites.length === 0 && <p>No prerequisite relationships recorded.</p>}
        {prerequisites.prerequisites.map((item) => (
          <div className="authoring-objective" key={item.prerequisite_id}>
            <strong>{titleById[item.prerequisite_objective_id] ?? item.prerequisite_objective_id} → {titleById[item.objective_id] ?? item.objective_id}</strong>
            <p>{item.dependency_type} · {item.provenance_type}</p>
            <p>{item.rationale}</p>
          </div>
        ))}
  </>

  return (
    <section className="authoring-workspace">
      <button className="text-button" onClick={onBack}>← Curricula</button>
      <div className="authoring-row page-heading">
        <div>
          <h1>{curriculum.title}</h1>
          <p>{statusLabels[curriculum.status]} · Revision {revision} · {curriculum.subject}{curriculum.grade_level ? ' · ' + curriculum.grade_level : ''}</p>
        </div>
        <div className="authoring-actions">
          {isDraft && <button className="secondary-button" disabled={disabled} onClick={() => openStep('details')}>Edit details</button>}
          <button className="secondary-button" disabled={busy} onClick={refresh}>Refresh</button>
        </div>
      </div>

      <nav className="authoring-workflow-nav" aria-label="Curriculum authoring steps">
        {workflow.steps.map((item) => <button key={item.id} type="button" disabled={busy}
          aria-current={activePath !== 'details' && item.id === step ? 'step' : undefined}
          onClick={() => openStep(item.id)}>
          <strong>{item.label}</strong><span>{item.description}</span>
        </button>)}
      </nav>
      {processing && <p className="authoring-notice" role="status">Processing is active. Status refreshes automatically; you can leave this page and return later.</p>}
      {!consistent && <p className="authoring-notice" role="status">Refreshing curriculum revision. Editing and publication are unavailable until all records agree.</p>}
      {busy && <p className="authoring-notice" role="status">Saving changes…</p>}
      {notice && <p className="authoring-notice" role="status">{notice}</p>}
      {actionError && <p className="error-message" role="alert">{actionError}</p>}
      {!isDraft && curriculum.status !== 'in_review' && <p className="progress-note">This revision is read-only.</p>}

      {activePath === 'details' ? <article className="authoring-step-panel">
        <h2>Curriculum details</h2>
        {isDraft ? <MetadataForm key={revision} initial={curriculum} buttonLabel="Save details" disabled={disabled}
          onSave={(metadata) => mutate(async () => {
            await updateCurriculum(curriculumId, revision, metadata)
            setNotice('Curriculum details saved.')
          })} /> : <p>This curriculum is read-only.</p>}
        <button type="button" className="text-button review-actions" onClick={() => openStep()}>Return to workflow</button>
      </article> : <>
        {isDraft && step !== workflow.recommended && consistent && !processing && <div className="authoring-suggested">
          <button type="button" className="text-button" disabled={busy} onClick={() => openStep(workflow.recommended)}>
            Go to recommended step: {workflow.steps.find((item) => item.id === workflow.recommended)?.label}
          </button>
        </div>}

        {step === 'sources' && <article className="authoring-step-panel">
          <h2>Source documents</h2>
          {isDraft && <>
            <p>Upload your syllabus or learning outcomes. Text is extracted automatically after upload.</p>
            <form className="authoring-upload" onSubmit={uploadAndExtract}>
              <label className="school-field">Syllabus file (PDF, Markdown or TXT)
                <input disabled={disabled} type="file" accept=".pdf,.md,.txt"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
              </label>
              <button className={allExtracted ? 'secondary-button' : 'primary-button'} type="submit" disabled={!file || disabled}>Upload and extract text</button>
            </form>
          </>}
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
          <div className="authoring-next">
            {isDraft && !allExtracted && !structureExists && <button className="secondary-button" disabled={disabled} onClick={() => setReviewView('structure')}>Build structure manually</button>}
            {nextButton('outline', 'Continue to structure', isDraft && !allExtracted && !structureExists)}
          </div>
        </article>}

        {step === 'outline' && <article className="authoring-step-panel">
          <div className="authoring-row"><div><h2>Curriculum structure</h2>
            <p>{structure.units.length} units · {objectives.length} learning objectives</p></div>
            {isDraft && <div className="authoring-actions">
              {generationButton('structure', structureExists, allExtracted, 'structure', !structureExists && allExtracted)}
              <button className="secondary-button" disabled={disabled} onClick={() => setReviewView('structure')}>{structureExists ? 'Edit structure' : 'Build manually'}</button>
            </div>}
          </div>
          {jobs.structure && <JobStatus job={jobs.structure} />}
          {!structureExists && <p>{allExtracted ? 'Generate the units, topics and objectives from your extracted text, or build them manually.' : 'Upload and extract a source document or build the structure manually.'}</p>}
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
          <div className="authoring-next">
            <button type="button" className="text-button" onClick={() => openStep('sources')}>← Source documents</button>
            {nextButton('dependencies', 'Continue to prerequisites', isDraft && (disabled || workflow.incompleteStructure))}
          </div>
        </article>}

        {step === 'dependencies' && <article className="authoring-step-panel">
          <div className="authoring-row"><div><h2>Prerequisites</h2>
            <p>Review the proposed relationships between learning objectives. A curriculum may have no prerequisite relationships.</p></div>
          </div>
          {jobs.prerequisites && <JobStatus job={jobs.prerequisites} />}
          {workflow.invalidGraph && <p role="alert" className="error-message">The prerequisite graph needs correction before publication.</p>}
          {isDraft && <div className="authoring-actions">
            {generationButton('prerequisites', prerequisitesExist, canReview, 'prerequisites', !prerequisitesExist && jobs.prerequisites?.status !== 'succeeded')}
            <button className="secondary-button" disabled={disabled || !canReview} onClick={() => setReviewView('prerequisites')}>Review or edit relationships</button>
          </div>}
          <div className="authoring-graph">{graph}</div>
          <div className="authoring-next">
            <button type="button" className="text-button" onClick={() => openStep('outline')}>← Structure</button>
            {nextButton('alignment', 'Continue to skill alignment', isDraft && (disabled || !canReview), !isDraft || prerequisitesExist || jobs.prerequisites?.status === 'succeeded')}
          </div>
        </article>}

        {step === 'alignment' && <article className="authoring-step-panel">
          <h2>Skill alignment</h2>
          <p>Connect curriculum objectives to the current canonical skill catalog for verified practice. Objectives outside the catalog remain part of the curriculum.</p>
          <div className="authoring-review-progress">
            <strong>{workflow.reviewedCount} of {workflow.objectiveCount} objectives reviewed</strong>
            <progress value={workflow.reviewedCount} max={Math.max(1, workflow.objectiveCount)} aria-label="Recorded objective reviews" />
            <span>{Math.max(0, workflow.objectiveCount - workflow.reviewedCount)} still require review</span>
          </div>
          {jobs['skill-mappings'] && <JobStatus job={jobs['skill-mappings']} />}
          {isDraft && <div className="authoring-actions">
            {generationButton('skill-mappings', mappingExists, canReview, 'skill recommendations', !mappingExists && !workflow.reviewComplete)}
            <button className={mappingExists && !workflow.reviewComplete ? 'primary-button' : 'secondary-button'}
              disabled={disabled || mappings.objectives.length === 0} onClick={() => setReviewView('mappings')}>
              {workflow.reviewComplete ? 'View or edit reviews' : mappingRecommendations.size ? 'Review AI recommendations' : 'Review objectives'}
            </button>
          </div>}
          {mappingRecommendations.size > 0 && <p className="progress-note">{mappingRecommendations.size} pending AI recommendations. Review matched proposals and objectives outside the catalog in groups, then resolve exceptions.</p>}
          {mappings.objectives.length > 0 && <details className="authoring-detail-list">
            <summary>View recorded mappings ({mappings.objectives.length} objectives)</summary>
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
          </details>}
          <div className="authoring-next">
            <button type="button" className="text-button" onClick={() => openStep('dependencies')}>← Prerequisites</button>
            {nextButton('publish', 'Continue to publication', isDraft && (disabled || !workflow.reviewComplete))}
          </div>
        </article>}

        {step === 'publish' && <article className="authoring-step-panel">
          <h2>{curriculum.status === 'approved' ? 'Published curriculum' : curriculum.status === 'archived' ? 'Archived curriculum' : 'Publication'}</h2>
          <dl className="authoring-publication-summary">
            <div><dt>Units</dt><dd>{structure.units.length}</dd></div>
            <div><dt>Learning objectives</dt><dd>{objectives.length}</dd></div>
            <div><dt>Objective reviews</dt><dd>{workflow.reviewedCount}/{workflow.objectiveCount}</dd></div>
          </dl>
          {curriculum.status === 'approved' || curriculum.status === 'archived' ? <>
            <p>{curriculum.status === 'approved' ? 'This published revision is immutable. Archiving retains its history.' : 'This curriculum is archived. Existing history is retained.'}</p>
            {curriculum.status === 'approved' && <button className="secondary-button" disabled={disabled} onClick={() => lifecycle('archive')}>Archive curriculum</button>}
          </> : <>
            {consistent && readiness.ready && !processing ? <p className="authoring-notice">All backend readiness checks passed.</p> : <>
              <h3>Before publication</h3>
              {readiness.issues.length > 0 ? <ul className="authoring-readiness-list">
                {readiness.issues.map((issue) => <li key={issue.code}>
                  <span>{issue.message} {issue.objective_ids.length > 0 && `(${issue.objective_ids.length} objectives)`}</span>
                  {isDraft && issueStep(issue.code) !== 'publish' && <button type="button" className="text-button" disabled={busy} onClick={() => openStep(issueStep(issue.code))}>Resolve</button>}
                </li>)}
              </ul> : <p>Wait until all curriculum records and processing are current.</p>}
            </>}
            {isDraft ? <div className="authoring-next">
              <button type="button" className="text-button" onClick={() => openStep('alignment')}>← Skill alignment</button>
              <button className="primary-button" disabled={disabled || !workflow.canSubmit} onClick={() => lifecycle('submit-for-review')}>Submit for review</button>
            </div> : <>
              <h3>Confirm prerequisite review</h3>
              {graph}
              <label className="review-check authoring-confirm">
                <input type="checkbox" disabled={disabled || !workflow.canPublish} checked={prerequisitesReviewedRevision === revision}
                  onChange={(event) => setPrerequisitesReviewedRevision(event.target.checked ? revision : null)} />
                I have reviewed the prerequisite graph and confirm this curriculum is ready for publication.
              </label>
              <div className="authoring-next">
                <button className="secondary-button" disabled={disabled} onClick={() => lifecycle('return-to-draft')}>Return to draft</button>
                <button className="primary-button" disabled={disabled || !workflow.canPublish || prerequisitesReviewedRevision !== revision}
                  onClick={() => lifecycle('approve')}>Publish curriculum</button>
              </div>
            </>}
          </>}
        </article>}
      </>}
    </section>
  )
}

export default function CurriculumManager() {
  const [state, setState] = useState<LoadState<{
    items: CurriculumRecord[]; total: number; limit: number; offset: number
  }>>({ status: 'loading' })
  const { parts, go } = useWorkspaceNavigation()
  const creating = parts[1] === 'new'
  const selected = creating ? null : parts[1] ?? null
  function setSelected(id: string | null) { go(id ? ['curricula', id, 'edit'] : ['curricula']) }
  const [statusFilter, setStatusFilter] = useState<CurriculumStatus | ''>('')
  const [offset, setOffset] = useState(0)
  const [refreshKey, setRefreshKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    if (selected || creating) return
    let cancelled = false
    loadCurricula(offset, statusFilter || undefined)
      .then((data) => { if (!cancelled) setState({ status: 'ready', data }) })
      .catch((error: unknown) => { if (!cancelled) setState({ status: 'error', message: messageFor(error) }) })
    return () => { cancelled = true }
  }, [offset, statusFilter, refreshKey, selected, creating])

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

  if (creating) return <section className="authoring-workspace">
    <button className="text-button" disabled={busy} onClick={() => go(['curricula'])}>← Curricula</button>
    <div className="page-heading"><h1>Create curriculum</h1><p>Start with a title, subject and grade level. Add the syllabus in the next step.</p></div>
    <article className="authoring-step-panel">
      <MetadataForm disabled={busy} buttonLabel={busy ? 'Creating…' : 'Create draft'} onSave={createDraft} />
      {actionError && <p role="alert" className="error-message">{actionError}</p>}
    </article>
  </section>

  return (
    <section className="authoring-workspace">
      <div className="page-heading authoring-row">
        <div><h1>Curriculum management</h1>
        <p>Manage your drafts and published curricula.</p></div>
        <button className="primary-button" type="button" onClick={() => { setActionError(''); go(['curricula', 'new']) }}>Create curriculum</button>
      </div>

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
