import { useEffect, useState } from 'react'
import { objectiveReviewComplete } from '../services/curriculumWorkflow'
import { acceptMappingRecommendation, groupReviewCandidates, loadCanonicalSkills, recommendedObjectiveReview } from '../services/curriculum'
import type {
  AuthoringObjective,
  AuthoringTopic,
  AuthoringUnit,
  CanonicalSkill,
  MappingSuggestion,
  MappingReviewDraft,
  ObjectiveMapping,
  PrerequisiteReview,
  SelectedReview,
  SkillMapping,
} from '../services/curriculum'

type ObjectiveEntry = AuthoringObjective & { objective_id: string }

function replaceAt<T>(items: T[], index: number, value: T) {
  return items.map((item, itemIndex) => itemIndex === index ? value : item)
}

function removeAt<T>(items: T[], index: number) {
  return items.filter((_, itemIndex) => itemIndex !== index)
}

function blankObjective(): AuthoringObjective {
  return { objective_id: null, title: '', description: '', success_criteria: [''], source_references: [] }
}

function blankTopic(): AuthoringTopic {
  return { topic_id: null, title: '', description: null, objectives: [blankObjective()], source_references: [] }
}

function blankUnit(): AuthoringUnit {
  return { unit_id: null, title: '', description: null, topics: [blankTopic()], source_references: [] }
}

function structureIsValid(units: AuthoringUnit[]) {
  return units.length > 0 && units.every((unit) =>
    Boolean(unit.title.trim()) && unit.topics.length > 0 && unit.topics.every((topic) =>
      Boolean(topic.title.trim()) && topic.objectives.length > 0 && topic.objectives.every((objective) =>
        Boolean(objective.title.trim() && objective.description.trim()) &&
        objective.success_criteria.length > 0 && objective.success_criteria.every((criterion) => Boolean(criterion.trim())),
      ),
    ),
  )
}

function ContentFields({
  title, description, disabled, onTitle, onDescription,
}: {
  title: string
  description: string | null
  disabled: boolean
  onTitle: (value: string) => void
  onDescription: (value: string) => void
}) {
  return (
    <>
      <label className="school-field">Title
        <input value={title} maxLength={250} disabled={disabled} required
          onChange={(event) => onTitle(event.target.value)} />
      </label>
      <label className="school-field">Description
        <textarea value={description ?? ''} rows={3} disabled={disabled}
          onChange={(event) => onDescription(event.target.value)} />
      </label>
    </>
  )
}

export function StructureEditor({ units, lockedObjectiveIds, disabled, onSave }: {
  units: AuthoringUnit[]
  lockedObjectiveIds: Set<string>
  disabled: boolean
  onSave: (units: AuthoringUnit[]) => void
}) {
  const [draft, setDraft] = useState(units)
  const locked = (objective: AuthoringObjective) =>
    objective.objective_id !== null && lockedObjectiveIds.has(objective.objective_id)

  return (
    <form onSubmit={(event) => {
      event.preventDefault()
      if (!disabled && structureIsValid(draft)) onSave(draft)
    }}>
      <p>Review titles, descriptions and success criteria before generating dependencies. Existing identifiers and source references are retained.</p>
      <p className="progress-note">Objectives with existing prerequisites or skill mappings are protected from changes or removal.</p>
      {draft.map((unit, ui) => {
        const updateUnit = (value: AuthoringUnit) => setDraft((current) => replaceAt(current, ui, value))
        return (
          <details className="curriculum-unit review-unit" key={unit.unit_id ?? ui}>
            <summary>{unit.title || 'New unit'}</summary>
            <ContentFields title={unit.title} description={unit.description} disabled={disabled}
              onTitle={(title) => updateUnit({ ...unit, title })}
              onDescription={(description) => updateUnit({ ...unit, description: description || null })} />
            <p className="progress-note">{unit.source_references.length} source references</p>
            {unit.topics.map((topic, ti) => {
              const updateTopic = (value: AuthoringTopic) =>
                updateUnit({ ...unit, topics: replaceAt(unit.topics, ti, value) })
              return (
                <details className="authoring-topic review-topic" key={topic.topic_id ?? ti}>
                  <summary>{topic.title || 'New topic'}</summary>
                  <ContentFields title={topic.title} description={topic.description} disabled={disabled}
                    onTitle={(title) => updateTopic({ ...topic, title })}
                    onDescription={(description) => updateTopic({ ...topic, description: description || null })} />
                  <p className="progress-note">{topic.source_references.length} source references</p>
                  {topic.objectives.map((objective, oi) => {
                    const updateObjective = (value: AuthoringObjective) =>
                      updateTopic({ ...topic, objectives: replaceAt(topic.objectives, oi, value) })
                    return (
                      <details className="authoring-objective" key={objective.objective_id ?? oi}>
                        <summary>{objective.title || 'New objective'}{locked(objective) ? ' · Protected' : ''}</summary>
                        <ContentFields title={objective.title} description={objective.description} disabled={disabled || locked(objective)}
                          onTitle={(title) => updateObjective({ ...objective, title })}
                          onDescription={(description) => updateObjective({ ...objective, description })} />
                        <label className="school-field">Success criteria (one per line)
                          <textarea rows={4} value={objective.success_criteria.join('\n')}
                            disabled={disabled || locked(objective)}
                            onChange={(event) => updateObjective({ ...objective, success_criteria: event.target.value.split('\n') })} />
                        </label>
                        <p className="progress-note">{objective.source_references.length} source references</p>
                        <button type="button" className="secondary-button" disabled={disabled || locked(objective)}
                          onClick={() => updateTopic({ ...topic, objectives: removeAt(topic.objectives, oi) })}>Remove objective</button>
                      </details>
                    )
                  })}
                  <div className="authoring-actions review-actions">
                    <button type="button" className="secondary-button" disabled={disabled}
                      onClick={() => updateTopic({ ...topic, objectives: [...topic.objectives, blankObjective()] })}>Add objective</button>
                    <button type="button" className="secondary-button" disabled={disabled || topic.objectives.some(locked)}
                      onClick={() => updateUnit({ ...unit, topics: removeAt(unit.topics, ti) })}>Remove topic</button>
                  </div>
                </details>
              )
            })}
            <div className="authoring-actions review-actions">
              <button type="button" className="secondary-button" disabled={disabled}
                onClick={() => updateUnit({ ...unit, topics: [...unit.topics, blankTopic()] })}>Add topic</button>
              <button type="button" className="secondary-button"
                disabled={disabled || unit.topics.some((topic) => topic.objectives.some(locked))}
                onClick={() => setDraft((current) => removeAt(current, ui))}>Remove unit</button>
            </div>
          </details>
        )
      })}
      <div className="authoring-actions review-actions">
        <button type="button" className="secondary-button" disabled={disabled}
          onClick={() => setDraft((current) => [...current, blankUnit()])}>Add unit</button>
        <button type="submit" className="primary-button" disabled={disabled || !structureIsValid(draft)}>Save structure</button>
      </div>
    </form>
  )
}

export function PrerequisiteEditor({ objectives, prerequisites, disabled, onSave }: {
  objectives: ObjectiveEntry[]
  prerequisites: PrerequisiteReview[]
  disabled: boolean
  onSave: (prerequisites: PrerequisiteReview[]) => void
}) {
  // Existing endpoints stay fixed so their original provenance is not reassigned.
  const [draft, setDraft] = useState(() => prerequisites.map((relationship) => ({ relationship, existing: true })))
  const titles = new Map(objectives.map((objective) => [objective.objective_id, objective.title]))
  const pairs = draft.map(({ relationship }) => relationship.prerequisite_objective_id + ':' + relationship.objective_id)
  const valid = new Set(pairs).size === pairs.length && draft.every(({ relationship }) =>
    titles.has(relationship.objective_id) && titles.has(relationship.prerequisite_objective_id) &&
    relationship.objective_id !== relationship.prerequisite_objective_id && Boolean(relationship.rationale.trim()),
  )

  return (
    <form onSubmit={(event) => {
      event.preventDefault()
      if (!disabled && valid) onSave(draft.map(({ relationship }) => relationship))
    }}>
      <p>Review each dependency, remove incorrect relationships or add a missing one. The service validates the complete graph.</p>
      {draft.length === 0 && <p>No prerequisites. This is permitted if the educator confirms the curriculum does not need them.</p>}
      {draft.map(({ relationship, existing }, index) => {
        const update = (value: PrerequisiteReview) =>
          setDraft((current) => replaceAt(current, index, { relationship: value, existing }))
        return (
          <div className="authoring-objective" key={index}>
            {existing ? <strong>{titles.get(relationship.prerequisite_objective_id)} → {titles.get(relationship.objective_id)}</strong> : (
              <div className="authoring-form-grid">
                <label className="school-field">Prerequisite objective
                  <select value={relationship.prerequisite_objective_id} disabled={disabled} required
                    onChange={(event) => update({ ...relationship, prerequisite_objective_id: event.target.value })}>
                    <option value="">Select objective</option>
                    {objectives.map((objective) => <option key={objective.objective_id} value={objective.objective_id}>{objective.title}</option>)}
                  </select>
                </label>
                <label className="school-field">Dependent objective
                  <select value={relationship.objective_id} disabled={disabled} required
                    onChange={(event) => update({ ...relationship, objective_id: event.target.value })}>
                    <option value="">Select objective</option>
                    {objectives.map((objective) => <option key={objective.objective_id} value={objective.objective_id}>{objective.title}</option>)}
                  </select>
                </label>
              </div>
            )}
            <label className="school-field">Dependency
              <select value={relationship.dependency_type} disabled={disabled}
                onChange={(event) => update({ ...relationship, dependency_type: event.target.value as PrerequisiteReview['dependency_type'] })}>
                <option value="required">Required</option>
                <option value="recommended">Recommended</option>
              </select>
            </label>
            <label className="school-field">Rationale
              <textarea rows={2} value={relationship.rationale} disabled={disabled} required
                onChange={(event) => update({ ...relationship, rationale: event.target.value })} />
            </label>
            <p className="progress-note">{relationship.source_references.length} source references</p>
            <button type="button" className="secondary-button" disabled={disabled}
              onClick={() => setDraft((current) => removeAt(current, index))}>Remove relationship</button>
          </div>
        )
      })}
      <div className="authoring-actions review-actions">
        <button type="button" className="secondary-button" disabled={disabled || objectives.length < 2}
          onClick={() => setDraft((current) => [...current, {
            existing: false,
            relationship: { objective_id: '', prerequisite_objective_id: '', dependency_type: 'required', rationale: '', source_references: [] },
          }])}>Add relationship</button>
        <button type="submit" className="primary-button" disabled={disabled || !valid}>Save prerequisites</button>
      </div>
    </form>
  )
}

type ReviewDraft = MappingReviewDraft
type ReviewFilter = 'pending' | 'mapped' | 'unsupported' | 'attention' | 'reviewed'

function initialReview(objective: ObjectiveMapping, suggestion: MappingSuggestion | undefined): ReviewDraft {
  const suggestedResolution = suggestion?.status === 'mapped' || suggestion?.status === 'unsupported'
    ? suggestion.status : ''
  return {
    resolution: objective.resolution_status === 'mapped' || objective.resolution_status === 'unsupported'
      ? objective.resolution_status : suggestedResolution,
    rationale: objective.resolution_rationale ?? suggestion?.rationale ?? '',
    mappings: objective.mappings,
    selected: false,
    bulkExcluded: false,
  }
}

function validReview(draft: ReviewDraft) {
  if (!draft.resolution || !draft.rationale.trim()) return false
  if (draft.mappings.some((mapping) =>
    mapping.review_status === 'proposed' || !mapping.rationale.trim() ||
    (mapping.review_status === 'approved' && mapping.skill_status !== 'active'),
  )) return false

  const approvedAlignment = draft.mappings.some((mapping) =>
    mapping.review_status === 'approved' && ['direct', 'partial'].includes(mapping.alignment_type),
  )
  return (draft.resolution === 'mapped') === approvedAlignment
}

export function MappingEditor({ objectives, mappings, suggestions, disabled, onSave }: {
  objectives: ObjectiveEntry[]
  mappings: ObjectiveMapping[]
  suggestions: Map<string, MappingSuggestion>
  disabled: boolean
  onSave: (reviews: SelectedReview[]) => void
}) {
  const [drafts, setDrafts] = useState(() => mappings.map((objective) =>
    initialReview(objective, suggestions.get(objective.objective_id)),
  ))
  const [skills, setSkills] = useState<CanonicalSkill[]>([])
  const [catalogError, setCatalogError] = useState('')
  const [filter, setFilter] = useState<ReviewFilter>(() => {
    if (mappings.some((objective) =>
      recommendedObjectiveReview(objective, suggestions.get(objective.objective_id))?.resolution_status === 'mapped',
    )) return 'mapped'
    if (mappings.some((objective) =>
      recommendedObjectiveReview(objective, suggestions.get(objective.objective_id))?.resolution_status === 'unsupported',
    )) return 'unsupported'
    return mappings.some((objective) => !objectiveReviewComplete(objective)) ? 'attention' : 'reviewed'
  })
  const objectiveById = new Map(objectives.map((objective) => [objective.objective_id, objective]))

  useEffect(() => {
    let cancelled = false
    loadCanonicalSkills()
      .then((result) => { if (!cancelled) setSkills(result) })
      .catch((error: unknown) => {
        if (!cancelled) setCatalogError(error instanceof Error ? error.message : 'Canonical skill catalog unavailable.')
      })
    return () => { cancelled = true }
  }, [])

  function update(index: number, value: ReviewDraft) {
    setDrafts((current) => replaceAt(current, index, value))
  }

  function save() {
    const reviews: SelectedReview[] = []
    for (const [index, draft] of drafts.entries()) {
      if (!draft.selected || !draft.resolution || !validReview(draft)) continue
      reviews.push({
        objectiveId: mappings[index].objective_id,
        review: {
          resolution_status: draft.resolution,
          resolution_rationale: draft.rationale,
          mappings: draft.mappings.map(({ skill_id, alignment_type, rationale, review_status }) => ({
            skill_id, alignment_type, rationale, review_status,
          })),
        },
      })
    }
    if (reviews.length > 0 && !disabled) onSave(reviews)
  }

  const count = drafts.filter((draft) => draft.selected && validReview(draft)).length
  const rows = mappings.map((objective) => {
    const suggestion = suggestions.get(objective.objective_id)
    const recommendation = recommendedObjectiveReview(objective, suggestion)
    const reviewed = objectiveReviewComplete(objective)
    const category = reviewed ? 'reviewed' : recommendation?.resolution_status ?? 'attention'
    return { objective, suggestion, recommendation, category }
  })
  const reviewedCount = rows.filter((row) => row.category === 'reviewed').length
  const mappedCount = rows.filter((row) => row.category === 'mapped').length
  const unsupportedCount = rows.filter((row) => row.category === 'unsupported').length
  const attentionCount = rows.filter((row) => row.category === 'attention').length
  const group = filter === 'mapped' || filter === 'unsupported' ? filter : null
  const displayedObjectiveIds = new Set(rows.filter((row) =>
    row.category === group && objectiveById.has(row.objective.objective_id),
  ).map((row) => row.objective.objective_id))
  const groupCandidates = group
    ? groupReviewCandidates(mappings, suggestions, drafts, group, displayedObjectiveIds)
    : []

  function acceptGroup() {
    if (!group || disabled || groupCandidates.length === 0) return
    const label = group === 'mapped' ? 'matched' : 'outside-catalog'
    if (!window.confirm(`Confirm that you reviewed the ${groupCandidates.length} eligible ${label} recommendations displayed in this queue, including their alignments and rationales. Select them for saving?`)) return
    setDrafts((current) => {
      const selections = new Map(groupReviewCandidates(mappings, suggestions, current, group, displayedObjectiveIds)
        .map(({ index, draft }) => [index, draft]))
      return current.map((draft, index) => selections.get(index) ?? draft)
    })
  }

  return (
    <section>
      <div className="authoring-review-progress">
        <strong>{reviewedCount} of {mappings.length} objectives reviewed</strong>
        <progress value={reviewedCount} max={Math.max(1, mappings.length)} aria-label="Recorded objective reviews" />
        <span>{mappings.length - reviewedCount} remaining</span>
      </div>
      <p className="progress-note">Outside the current skill catalog means that an objective lacks a matching assessment skill, not that the learner lacks proficiency.</p>
      {catalogError && <p className="error-message" role="alert">{catalogError}</p>}
      <div className="mapping-review-toolbar">
        <nav className="mapping-review-queues" aria-label="Skill alignment review queues">
          {([
            { id: 'mapped', label: 'Matched', size: mappedCount },
            { id: 'unsupported', label: 'Outside catalog', size: unsupportedCount },
            { id: 'attention', label: 'Needs attention', size: attentionCount },
            { id: 'reviewed', label: 'Reviewed', size: reviewedCount },
            { id: 'pending', label: 'All pending', size: mappings.length - reviewedCount },
          ] as { id: ReviewFilter; label: string; size: number }[]).map((queue) => (
            <button type="button" key={queue.id} disabled={disabled} aria-pressed={filter === queue.id} onClick={() => setFilter(queue.id)}>
              {queue.label} <span>{queue.size}</span>
            </button>
          ))}
        </nav>
        <div className="authoring-row mapping-review-actions">
          <span role="status">{count} selected for saving</span>
          <div className="authoring-actions">
            {group && <button className="secondary-button" disabled={disabled || groupCandidates.length === 0} onClick={acceptGroup}>
              Accept reviewed group ({groupCandidates.length})
            </button>}
            <button className="primary-button" disabled={disabled || count === 0} onClick={save}>Save selected reviews</button>
          </div>
        </div>
      </div>
      {group && <p className="progress-note">Review the displayed proposals first. Manually edited or deselected items are excluded from group acceptance. Saving records your selected decisions across all queues.</p>}
      {!rows.some((row) => filter === 'pending' ? row.category !== 'reviewed' : row.category === filter) &&
        <p className="empty-state">No objectives in this queue.</p>}
      {rows.map(({ objective, suggestion, recommendation, category }, index) => {
        const draft = drafts[index]
        const original = objectiveById.get(objective.objective_id)
        if (filter === 'pending' ? category === 'reviewed' : category !== filter) return null
        const change = (value: ReviewDraft) => update(index, { ...value, selected: false, bulkExcluded: true })
        const categoryLabel = category === 'mapped' ? 'Matched recommendation'
          : category === 'unsupported' ? 'Outside skill catalog'
            : category === 'reviewed' ? 'Reviewed' : 'Needs attention'
        const title = `${objective.title} · ${draft.selected ? 'Selected for saving' : categoryLabel}`
        const ReviewRow = group ? 'article' : 'details'
        return (
          <ReviewRow className="curriculum-unit review-unit" key={objective.objective_id}>
            {group ? <h4 className="group-review-title">{title}</h4> : <summary>{title}</summary>}
            {original && (
              <>
                <p>{original.description}</p>
                <details className="mapping-review-criteria">
                  <summary>Success criteria ({original.success_criteria.length})</summary>
                  <ul className="authoring-issues">{original.success_criteria.map((criterion, ci) => <li key={ci}>{criterion}</li>)}</ul>
                </details>
              </>
            )}
            {suggestion && (
              <div className="authoring-mapping">
                <strong>AI recommendation: {suggestion.status === 'mapped' ? 'Matched' : suggestion.status === 'unsupported' ? 'Outside skill catalog' : 'Needs educator decision'}</strong>
                <p>{suggestion.rationale}</p>
                {objective.mappings.length === 0 ? <p>No canonical skill alignments proposed.</p> : (
                  <ul className="authoring-issues">
                    {objective.mappings.map((mapping) => (
                      <li key={mapping.skill_id}>
                        <strong>{mapping.skill_code} — {mapping.skill_name}</strong> ({mapping.alignment_type})
                        <p>{mapping.rationale}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            {recommendation && !draft.selected && (
              <div className="review-actions">
                <button className="primary-button" disabled={disabled}
                  onClick={() => update(index, acceptMappingRecommendation(objective, recommendation))}>
                  {recommendation.resolution_status === 'mapped' ? 'Accept AI recommendation' : 'Confirm outside skill catalog'}
                </button>
                <p className="progress-note">Confirms the displayed resolution and all listed alignments for saving.</p>
              </div>
            )}
            {draft.selected && (
              <div className="authoring-row review-actions">
                <p className="criterion-attained">Selected for saving</p>
                <button className="secondary-button" disabled={disabled}
                  onClick={() => update(index, { ...draft, selected: false, bulkExcluded: true })}>Remove from selection</button>
              </div>
            )}
            <details className="review-actions" open={!recommendation}>
              <summary className="authoring-summary">Edit decisions</summary>
            {draft.mappings.map((mapping, mi) => {
              const updateMapping = (value: SkillMapping) => change({ ...draft, mappings: replaceAt(draft.mappings, mi, value) })
              return (
                <div className="authoring-mapping" key={mapping.skill_id}>
                  <strong>{mapping.skill_code} — {mapping.skill_name}</strong>
                  {mapping.skill_status !== 'active' && <p>Inactive skill — cannot approve.</p>}
                  <div className="authoring-form-grid">
                    <label className="school-field">Alignment
                      <select value={mapping.alignment_type} disabled={disabled}
                        onChange={(event) => updateMapping({ ...mapping, alignment_type: event.target.value as SkillMapping['alignment_type'] })}>
                        <option value="direct">Direct</option>
                        <option value="partial">Partial</option>
                        <option value="supporting">Supporting</option>
                      </select>
                    </label>
                    <label className="school-field">Decision
                      <select value={mapping.review_status} disabled={disabled}
                        onChange={(event) => updateMapping({ ...mapping, review_status: event.target.value as SkillMapping['review_status'] })}>
                        <option value="proposed">Not reviewed</option>
                        <option value="approved" disabled={mapping.skill_status !== 'active'}>Approve</option>
                        <option value="rejected">Reject</option>
                      </select>
                    </label>
                  </div>
                  <label className="school-field">Alignment rationale
                    <textarea rows={2} value={mapping.rationale} disabled={disabled}
                      onChange={(event) => updateMapping({ ...mapping, rationale: event.target.value })} />
                  </label>
                  {!mapping.mapping_id && (
                    <button className="secondary-button" disabled={disabled}
                      onClick={() => change({ ...draft, mappings: removeAt(draft.mappings, mi) })}>Remove new alignment</button>
                  )}
                </div>
              )
            })}
            <label className="school-field">Add a canonical skill alignment
              <select value="" disabled={disabled || skills.length === 0}
                onChange={(event) => {
                  const skill = skills.find((candidate) => candidate.skill_id === event.target.value)
                  if (skill) change({ ...draft, mappings: [...draft.mappings, {
                    mapping_id: '', skill_id: skill.skill_id, skill_code: skill.skill_code,
                    skill_name: skill.name, skill_status: skill.status, alignment_type: 'partial',
                    rationale: '', review_status: 'proposed',
                  }] })
                }}>
                <option value="">Select a skill</option>
                {skills.filter((skill) => !draft.mappings.some((mapping) => mapping.skill_id === skill.skill_id))
                  .map((skill) => <option key={skill.skill_id} value={skill.skill_id}>{skill.skill_code} — {skill.name}</option>)}
              </select>
            </label>
            <label className="school-field">Objective resolution
              <select value={draft.resolution} disabled={disabled}
                onChange={(event) => change({ ...draft, resolution: event.target.value as ReviewDraft['resolution'] })}>
                <option value="">Choose resolution</option>
                <option value="mapped">Mapped (approved direct or partial alignment)</option>
                <option value="unsupported">Unsupported by current catalog</option>
              </select>
            </label>
            <label className="school-field">Resolution rationale
              <textarea rows={3} value={draft.rationale} disabled={disabled}
                onChange={(event) => change({ ...draft, rationale: event.target.value })} />
            </label>
            {!validReview(draft) && <p className="progress-note">Resolve the objective, decide all alignments and provide rationales before selecting this review.</p>}
            <label className="review-check">
              <input type="checkbox" checked={draft.selected} disabled={disabled || !validReview(draft)}
                onChange={(event) => update(index, { ...draft, selected: event.target.checked, bulkExcluded: true })} />
              I reviewed this objective and confirm these decisions.
            </label>
            </details>
          </ReviewRow>
        )
      })}
      <button className="primary-button review-actions" disabled={disabled || count === 0} onClick={save}>
        Save selected reviews ({count})
      </button>
    </section>
  )
}
