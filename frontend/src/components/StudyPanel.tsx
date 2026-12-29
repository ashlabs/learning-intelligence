import { useEffect, useState } from 'react'
import { loadPracticeHistory } from '../services/assessment'
import type { PracticeHistoryPage, PresentationScope } from '../services/assessment'
import type { LearningObjective } from '../services/api'
import { requestNextActivity } from '../services/orchestration'
import type { OrchestrationResult } from '../services/orchestration'
import { approvedStudyResources, recentObjectiveAttempts } from '../services/study'
import { PracticeRecapCard } from './PracticeHistory'
import type { PracticeTarget } from './PracticePanel'

function StudyResources({
  scope, revision, target,
}: {
  scope: PresentationScope
  revision: number
  target: PracticeTarget
}) {
  const [resources, setResources] = useState<OrchestrationResult['resources'] | null>(null)
  const [error, setError] = useState(false)
  const [retry, setRetry] = useState(0)
  const { learnerId, contextId, associationId } = scope
  const { objectiveId, skillId } = target

  useEffect(() => {
    let cancelled = false
    requestNextActivity({ learnerId, contextId, associationId }, {
      request_id: crypto.randomUUID(),
      curriculum_revision: revision,
      objective_id: objectiveId,
      skill_id: skillId,
      presentation_id: null,
      allow_repeat: false,
      assessment_scope: 'topic',
      mode: 'study',
      requested_difficulty: 'standard',
    }).then((result) => {
      if (cancelled) return
      const selected = result.decision.selected
      if (selected.action !== 'study_resources' ||
        selected.target.objective_id !== objectiveId || selected.target.skill_id !== skillId ||
        result.presentation || result.generation_job_id ||
        result.execution_status === 'requires_learner_action') {
        throw new Error('Study resource scope or activity mismatch.')
      }
      setResources(approvedStudyResources(result.resources))
    }).catch(() => { if (!cancelled) setError(true) })
    return () => { cancelled = true }
  }, [learnerId, contextId, associationId, revision, objectiveId, skillId, retry])

  if (error) return (
    <>
      <p role="alert">Study resources are temporarily unavailable.</p>
      <button className="secondary-button" onClick={() => {
        setError(false)
        setResources(null)
        setRetry((value) => value + 1)
      }}>Try again</button>
    </>
  )
  if (!resources) return <p role="status">Finding approved study resources…</p>
  if (!resources.length) return <p>No approved resources are available for this skill.</p>

  return (
    <ul className="practice-resource-list">
      {resources.map((resource) => (
        <li key={resource.url}>
          <a href={resource.url} target="_blank" rel="noopener noreferrer">{resource.title}</a>
          <span>{resource.provider}{resource.discovery_mode === 'verified_chapter_fallback' ? ' · Chapter outline' : ''}</span>
        </li>
      ))}
    </ul>
  )
}

function ObjectiveRecap({
  scope, revision, objective, onHistory,
}: {
  scope: PresentationScope
  revision: number
  objective: LearningObjective
  onHistory: () => void
}) {
  const [page, setPage] = useState<PracticeHistoryPage | null>(null)
  const [error, setError] = useState(false)
  const { learnerId, contextId, associationId } = scope

  useEffect(() => {
    let cancelled = false
    loadPracticeHistory({ learnerId, contextId, associationId }, 0, 20)
      .then((result) => { if (!cancelled) setPage(result) })
      .catch(() => { if (!cancelled) setError(true) })
    return () => { cancelled = true }
  }, [learnerId, contextId, associationId])

  const entries = recentObjectiveAttempts(page?.entries ?? [], objective.objective_id, revision)

  return (
    <section className="study-section">
      <div className="study-section-heading">
        <h3>Recent practice recap</h3>
        <button className="text-button" onClick={onHistory}>Full learning history</button>
      </div>
      <p className="progress-note">Up to five responses for this objective from your latest 20 curriculum attempts, on the current revision.</p>
      {error ? <p role="alert">Practice history is temporarily unavailable.</p>
        : !page ? <p role="status">Loading your recent attempts…</p>
          : !entries.length ? <p>No recent attempts for this objective.</p>
            : entries.map((entry) => (
              <PracticeRecapCard key={entry.assessment_attempt_id} entry={entry} title={objective.title} />
            ))}
    </section>
  )
}

export function StudyPanel({
  scope, revision, objective, targets, preferredSkillId, onBack, onPractice, onHistory,
}: {
  scope: PresentationScope
  revision: number
  objective: LearningObjective
  targets: PracticeTarget[]
  preferredSkillId?: string
  onBack: () => void
  onPractice: (target: PracticeTarget) => void
  onHistory: () => void
}) {
  const [skillId, setSkillId] = useState(preferredSkillId ?? targets[0]?.skillId ?? '')
  const target = targets.find((candidate) => candidate.skillId === skillId) ?? targets[0]

  return (
    <section className="study-panel">
      <header className="practice-heading">
        <button className="text-button" onClick={onBack}>← Back to curriculum</button>
        <h2>{objective.title}</h2>
      </header>

      <section className="study-section">
        <h3>What to learn</h3>
        <p>{objective.description}</p>
        {objective.success_criteria.length > 0 && (
          <>
            <h4>Check your understanding</h4>
            <ul>{objective.success_criteria.map((criterion, index) => <li key={index}>{criterion}</li>)}</ul>
          </>
        )}
        <p className="progress-note">From your published curriculum.</p>
      </section>

      <section className="study-section">
        <div className="study-section-heading">
          <h3>Study resources</h3>
          {target && <button className="primary-button" onClick={() => onPractice(target)}>Start practice</button>}
        </div>
        {targets.length > 1 && (
          <label className="school-field">
            Skill to review
            <select value={target?.skillId ?? ''} onChange={(event) => setSkillId(event.target.value)}>
              {targets.map((candidate) => (
                <option key={candidate.skillId} value={candidate.skillId}>
                  {candidate.skillCode} · {candidate.alignment === 'Direct' ? 'Direct skill' : 'Related skill'}
                </option>
              ))}
            </select>
          </label>
        )}
        {target ? (
          <>
            <p className="progress-note">
              {target.skillCode} · {target.alignment === 'Direct' ? 'Direct skill' : 'Related skill — resources may cover only part of this objective'}
            </p>
            <StudyResources key={target.skillId} scope={scope} revision={revision} target={target} />
          </>
        ) : (
          <p className="progress-note">This objective is available to study, but has no supported practice or resource mapping yet.</p>
        )}
      </section>
      <ObjectiveRecap scope={scope} revision={revision} objective={objective} onHistory={onHistory} />
    </section>
  )
}
