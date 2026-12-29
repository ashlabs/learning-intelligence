import { useEffect, useState } from 'react'
import { loadCurriculumProgress } from '../services/api'
import type {
  CurriculumProgress,
  MappedSkillProgress,
  PublishedCurriculum,
  UnitMilestone,
} from '../services/api'
import { PracticeHistory } from './PracticeHistory'
import { DiagnosticPanel } from './DiagnosticPanel'
import { buildDiagnosticPlan } from '../services/diagnostic'
import type { PracticeHistoryEntry } from '../services/assessment'
import { PracticePanel } from './PracticePanel'
import type { PracticeTarget } from './PracticePanel'

interface Props {
  learnerId: string
  contextId: string
  associationId: string
  published: PublishedCurriculum
  showHistory?: boolean
  unitMilestones?: UnitMilestone[]
}

// The authoritative Learner Intelligence criterion is three consecutive
// eligible independent correct answers; attainment remains recorded.
const PRACTICE_GOAL = 3

function SkillProgress({
  mapping,
  alignment,
  onPractice,
}: {
  mapping: MappedSkillProgress
  alignment: 'Direct' | 'Partial'
  onPractice: () => void
}) {
  const state = mapping.state
  const reached = Boolean(state?.criterion_attained_at)
  const started = Boolean(state?.total_evidence_count)
  const steps = reached ? PRACTICE_GOAL : Math.min(
    PRACTICE_GOAL,
    state?.current_correct_streak ?? 0,
  )

  return (
    <div className="learner-skill-progress">
      <div className="learner-progress-heading">
        <strong className={reached ? 'criterion-attained' : undefined}>
          {alignment === 'Partial' ? 'Related skill: ' : ''}
          {reached ? 'Practice goal reached' : started ? 'In progress' : 'Not started'}
        </strong>
        <span>{steps}/{PRACTICE_GOAL}</span>
      </div>
      <progress
        value={steps}
        max={PRACTICE_GOAL}
        aria-label={alignment === 'Partial' ? 'Related skill practice goal' : 'Skill practice goal'}
      />
      <button className="secondary-button practice-launch" onClick={onPractice}>
        {reached ? 'Practice again' : started ? 'Continue practice' : 'Start practice'}
      </button>
    </div>
  )
}

function SkillGoals({
  mappings,
  label,
}: {
  mappings: MappedSkillProgress[]
  label: string
}) {
  const skills = Array.from(new Map(mappings.map((mapping) => [mapping.skill_id, mapping])).values())
  if (skills.length === 0) return null

  const reached = skills.filter(({ state }) => Boolean(state?.criterion_attained_at)).length

  return (
    <div className="curriculum-goal">
      <div className="learner-progress-heading">
        <strong>{label}</strong>
        <span>{reached} of {skills.length}</span>
      </div>
      <progress value={reached} max={skills.length} aria-label={label} />
    </div>
  )
}

export function CurriculumUnits({
  learnerId,
  contextId,
  associationId,
  published,
  showHistory = false,
  unitMilestones = [],
}: Props) {
  const [progress, setProgress] =
    useState<CurriculumProgress | null>(null)

  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [refresh, setRefresh] = useState(0)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [diagnosticOpen, setDiagnosticOpen] = useState(false)

  const curriculumId = published.curriculum.curriculum_id
  const revision = published.curriculum.draft_revision
  const [practice, setPractice] = useState<PracticeTarget | null>(null)
  const [scopeAssessment, setScopeAssessment] =
    useState<{ scope: 'topic' | 'unit'; title: string } | null>(null)

  useEffect(() => {
    let cancelled = false

    loadCurriculumProgress(learnerId, contextId, associationId)
      .then((result) => {
        if (cancelled) return

        if (
          result.curriculum_id !== curriculumId ||
          result.curriculum_revision !== revision
        ) {
          setError('Curriculum revision mismatch. Refresh the page.')
          return
        }

        setProgress(result)
      })
      .catch(() => {
        if (!cancelled) {
          setError('Learner progress is currently unavailable.')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [learnerId, contextId, associationId, curriculumId, revision, refresh])

  const objectiveTitles = Object.fromEntries(
    published.structure.units.flatMap((unit) => unit.topics.flatMap((topic) =>
      topic.objectives.map((objective) => [objective.objective_id, objective.title]),
    )),
  )

  function targetForEntry(entry: PracticeHistoryEntry): PracticeTarget | null {
    const objective = progress?.objectives.find((item) => item.objective_id === entry.objective_id)
    const title = objectiveTitles[entry.objective_id]
    if (!objective || !title || !entry.skill_id) return null

    const direct = objective.direct_skill_progress.find((mapping) => mapping.skill_id === entry.skill_id)
    const partial = objective.partial_skill_progress.find((mapping) => mapping.skill_id === entry.skill_id)
    const mapping = direct ?? partial
    if (!mapping) return null

    return {
      objectiveId: entry.objective_id,
      objectiveTitle: title,
      skillId: mapping.skill_id,
      skillCode: mapping.skill_code,
      alignment: direct ? 'Direct' : 'Partial',
    }
  }

  function firstDirectTarget(objectiveIds: string[]): PracticeTarget | null {
    for (const objectiveId of objectiveIds) {
      const mapping = progress?.objectives.find((item) =>
        item.objective_id === objectiveId,
      )?.direct_skill_progress[0]

      if (mapping) {
        return {
          objectiveId,
          objectiveTitle: objectiveTitles[objectiveId],
          skillId: mapping.skill_id,
          skillCode: mapping.skill_code,
          alignment: 'Direct',
        }
      }
    }

    return null
  }

  function startScopeAssessment(
    assessmentScope: 'topic' | 'unit',
    title: string,
    target: PracticeTarget,
  ) {
    setScopeAssessment({ scope: assessmentScope, title })
    setPractice(target)
  }

  const diagnosticPlan = progress ? buildDiagnosticPlan(progress, published) : null
  if (diagnosticOpen && diagnosticPlan) {
    return (
      <DiagnosticPanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        plan={diagnosticPlan}
        onBack={() => {
          setDiagnosticOpen(false)
          setLoading(true)
          setProgress(null)
          setError(null)
          setRefresh((previous) => previous + 1)
        }}
        onPractice={(target) => {
          setDiagnosticOpen(false)
          setPractice(target)
        }}
      />
    )
  }

  if (practice) {
    return (
      <PracticePanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        target={practice}
        assessmentScope={scopeAssessment?.scope}
        assessmentTitle={scopeAssessment?.title}
        onBack={() => {
          setPractice(null)
          setScopeAssessment(null)
          setLoading(true)
          setProgress(null)
          setError(null)
          setRefresh((previous) => previous + 1)
        }}
      />
    )
  }

  if (historyOpen) {
    return (
      <PracticeHistory
        scope={{ learnerId, contextId, associationId }}
        objectiveTitles={objectiveTitles}
        targetForEntry={targetForEntry}
        onBack={() => setHistoryOpen(false)}
        onPractice={(target) => {
          setHistoryOpen(false)
          setPractice(target)
        }}
      />
    )
  }

  return (
    <>
      {showHistory && (
        <div className="curriculum-actions">
          <button className="primary-button" disabled={!diagnosticPlan?.targets.length}
            onClick={() => setDiagnosticOpen(true)}>
            Take diagnostic assessment
          </button>
          <button className="secondary-button" onClick={() => setHistoryOpen(true)}>
            Learning history
          </button>
        </div>
      )}

      {progress && (
        <div className="curriculum-goals">
          <SkillGoals
            label="Curriculum skill practice goals reached"
            mappings={progress.objectives.flatMap((objective) => objective.direct_skill_progress)}
          />
          <SkillGoals
            label="Related skill practice goals reached"
            mappings={progress.objectives.flatMap((objective) => objective.partial_skill_progress)}
          />
          <p className="progress-note">
            Reach each practice goal by answering three new questions correctly in a row without help.
          </p>
        </div>
      )}

      {loading && <p>Loading learner progress…</p>}
      {error && <p role="alert">{error}</p>}

      {published.structure.units.map((unit) => {
        const unitTarget = firstDirectTarget(unit.topics.flatMap((topic) =>
          topic.objectives.map((objective) => objective.objective_id),
        ))

        const milestone = unitMilestones.find((item) => item.unit_id === unit.unit_id)
        return (
          <details className="curriculum-unit" key={unit.unit_id} open>
            <summary>{unit.title}{milestone && ` · Target: ${milestone.target_date}`}</summary>
            {showHistory && unitTarget && (
              <div className="scope-assessment-actions">
                <button
                  className="secondary-button"
                  onClick={() => startScopeAssessment('unit', unit.title, unitTarget)}
                >
                  Assess unit
                </button>
              </div>
            )}

            {unit.topics.map((topic) => {
              const topicTarget = firstDirectTarget(
                topic.objectives.map((objective) => objective.objective_id),
              )

              return (
                <div className="curriculum-topic" key={topic.topic_id}>
                  <div className="curriculum-topic-heading">
                    <h4>{topic.title}</h4>
                    {showHistory && topicTarget && (
                      <button
                        className="text-button"
                        onClick={() => startScopeAssessment('topic', topic.title, topicTarget)}
                      >
                        Assess topic
                      </button>
                    )}
                  </div>

                  <ul>
                    {topic.objectives.map((objective) => {
                      const result = progress?.objectives.find(
                        (item) => item.objective_id === objective.objective_id,
                      )

                      return (
                        <li key={objective.objective_id}>
                          {objective.title}

                          {result?.coverage_status === 'unavailable' && (
                            <p className="progress-note">
                              Practice for this objective is not available yet.
                            </p>
                          )}

                          {result?.direct_skill_progress.map((mapping) => (
                            <SkillProgress
                              key={mapping.mapping_id}
                              mapping={mapping}
                              alignment="Direct"
                              onPractice={() => setPractice({
                                objectiveId: objective.objective_id,
                                objectiveTitle: objective.title,
                                skillId: mapping.skill_id,
                                skillCode: mapping.skill_code,
                                alignment: 'Direct',
                              })}
                            />
                          ))}

                          {result?.partial_skill_progress.map((mapping) => (
                            <SkillProgress
                              key={mapping.mapping_id}
                              mapping={mapping}
                              alignment="Partial"
                              onPractice={() => setPractice({
                                objectiveId: objective.objective_id,
                                objectiveTitle: objective.title,
                                skillId: mapping.skill_id,
                                skillCode: mapping.skill_code,
                                alignment: 'Partial',
                              })}
                            />
                          ))}

                          {progress && !result && (
                            <p className="progress-note">
                              Progress is not available for this objective yet.
                            </p>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )
            })}
          </details>
        )
      })}
    </>
  )
}