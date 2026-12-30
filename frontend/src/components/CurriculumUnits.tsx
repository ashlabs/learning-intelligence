import { useEffect, useState } from 'react'
import { loadCurriculumProgress } from '../services/api'
import { objectiveGoalProgress, summarizeObjectiveGoals } from '../services/progressSummary'
import { ObjectiveGoalBadge, ObjectiveProgressDistribution } from './ObjectiveProgress'
import { PersonalizedLearningPlan } from './PersonalizedLearningPlan'
import type { PracticeWindow } from '../services/learningPlan'
import type {
  CurriculumProgress,
  MappedSkillProgress,
  PublishedCurriculum,
  UnitMilestone,
} from '../services/api'
import { PracticeHistory } from './PracticeHistory'
import { StudyPanel } from './StudyPanel'
import { AssignedChecks } from './AssignedChecks'
import { assignedCheckPlan } from '../services/assignedChecks'
import { DiagnosticPanel } from './DiagnosticPanel'
import { buildDiagnosticPlan } from '../services/diagnostic'
import type { AssignedCheck, PracticeHistoryEntry } from '../services/assessment'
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
  onPractice?: () => void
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
      {onPractice && (
        <button className="secondary-button practice-launch" onClick={onPractice}>
          {reached ? 'Practice again' : started ? 'Continue practice' : 'Start practice'}
        </button>
      )}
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

// Recreate local learning state when the authorized learner, association or
// revision changes. Never show the previous scope's progress while loading.
export function CurriculumUnits(props: Props) {
  const key = [
    props.learnerId,
    props.contextId,
    props.associationId,
    props.published.curriculum.draft_revision,
  ].join(':')
  return <CurriculumUnitsView key={key} {...props} />
}

function CurriculumUnitsView({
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
  const [assignedCheck, setAssignedCheck] = useState<AssignedCheck | null>(null)
  const [study, setStudy] = useState<{
    objectiveId: string
    preferredSkillId?: string
    window?: PracticeWindow
  } | null>(null)

  const curriculumId = published.curriculum.curriculum_id
  const revision = published.curriculum.draft_revision
  const [practice, setPractice] = useState<PracticeTarget | null>(null)
  const [practiceWindow, setPracticeWindow] = useState<PracticeWindow | null>(null)
  const [scopeAssessment, setScopeAssessment] =
    useState<{ scope: 'topic' | 'unit'; title: string } | null>(null)

  useEffect(() => {
    let cancelled = false

    loadCurriculumProgress(learnerId, contextId, associationId)
      .then((result) => {
        if (cancelled) return

        if (
          result.learner_id !== learnerId ||
          result.context_id !== contextId ||
          result.curriculum_association_id !== associationId ||
          result.curriculum_id !== curriculumId ||
          result.curriculum_revision !== revision
        ) {
          setError('Curriculum progress scope or revision mismatch. Refresh the page.')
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

  const objectives = published.structure.units.flatMap((unit) =>
    unit.topics.flatMap((topic) => topic.objectives),
  )
  const objectiveTitles = Object.fromEntries(objectives.map((objective) => [objective.objective_id, objective.title]))

  const progressByObjective = new Map(
    progress?.objectives.map((objective) => [objective.objective_id, objective]),
  )
  const curriculumSummary = summarizeObjectiveGoals(Object.keys(objectiveTitles), progressByObjective)

  function targetForEntry(entry: PracticeHistoryEntry): PracticeTarget | null {
    const objective = progressByObjective.get(entry.objective_id)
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
      const mapping = progressByObjective.get(objectiveId)?.direct_skill_progress[0]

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

  const studyObjective = study && objectives.find((objective) => objective.objective_id === study.objectiveId)
  if (study && studyObjective) {
    const result = progressByObjective.get(studyObjective.objective_id)
    const targets = new Map<string, PracticeTarget>()
    for (const [alignment, mappings] of [
      ['Direct', result?.direct_skill_progress ?? []],
      ['Partial', result?.partial_skill_progress ?? []],
    ] as const) {
      for (const mapping of mappings) {
        if (!targets.has(mapping.skill_id)) targets.set(mapping.skill_id, {
          objectiveId: studyObjective.objective_id,
          objectiveTitle: studyObjective.title,
          skillId: mapping.skill_id,
          skillCode: mapping.skill_code,
          alignment,
        })
      }
    }
    return (
      <StudyPanel
        key={studyObjective.objective_id}
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        objective={studyObjective}
        targets={[...targets.values()]}
        preferredSkillId={study.preferredSkillId}
        onBack={() => setStudy(null)}
        onHistory={() => { setStudy(null); setHistoryOpen(true) }}
        onPractice={(target) => {
          setPracticeWindow(study.window && study.window.target.skillId === target.skillId ? study.window : null)
          setStudy(null)
          setPractice(target)
        }}
      />
    )
  }

  const diagnosticPlan = assignedCheck ? assignedCheckPlan(assignedCheck, revision) : progress ? buildDiagnosticPlan(progress, published) : null
  if (diagnosticOpen && diagnosticPlan) {
    return (
      <DiagnosticPanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        plan={diagnosticPlan}
        assignedTitle={assignedCheck?.title}
        onBack={() => {
          setDiagnosticOpen(false)
          setAssignedCheck(null)
          setLoading(true)
          setProgress(null)
          setError(null)
          setRefresh((previous) => previous + 1)
        }}
        onPractice={(target) => {
          setDiagnosticOpen(false)
          setAssignedCheck(null)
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
        practiceWindow={practiceWindow ?? undefined}
        assessmentScope={scopeAssessment?.scope}
        assessmentTitle={scopeAssessment?.title}
        onBack={() => {
          setPractice(null)
          setPracticeWindow(null)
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
            onClick={() => { setAssignedCheck(null); setDiagnosticOpen(true) }}>
            Take diagnostic assessment
          </button>
          <button className="secondary-button" onClick={() => setHistoryOpen(true)}>
            Learning history
          </button>
        </div>
      )}

      {showHistory && <AssignedChecks scope={{ learnerId, contextId, associationId }} revision={revision}
        onStart={(check) => { setAssignedCheck(check); setDiagnosticOpen(true) }} />}

      {progress && (
        <section className="curriculum-progress-overview" aria-label="Curriculum progress">
          <h3>Curriculum progress</h3>
          <ObjectiveProgressDistribution summary={curriculumSummary} />
          <div className="curriculum-goals">
            <SkillGoals
              label="Unique direct skill practice goals reached"
              mappings={progress.objectives.flatMap((objective) => objective.direct_skill_progress)}
            />
            <SkillGoals
              label="Unique related skill practice goals reached"
              mappings={progress.objectives.flatMap((objective) => objective.partial_skill_progress)}
            />
          </div>
          <p className="progress-note">
            A practice goal is reached after three eligible independent correct answers in a row.
            Canonical skill evidence is shared across your curricula; objective progress is not full objective mastery.
            Objectives supported only by related skills, or not yet supported, do not count toward direct progress.
          </p>
        </section>
      )}

      {showHistory && progress && (
        <PersonalizedLearningPlan
          learnerId={learnerId}
          published={published}
          progress={progress}
          milestones={unitMilestones}
          onPractice={(target, window) => {
            setPracticeWindow(window)
            setPractice(target)
          }}
          onStudy={(target, window) => setStudy({ objectiveId: target.objectiveId, preferredSkillId: target.skillId, window })}
          onRefresh={() => {
            setLoading(true)
            setProgress(null)
            setError(null)
            setRefresh((previous) => previous + 1)
          }}
        />
      )}

      {loading && <p>Loading learner progress…</p>}
      {error && <p role="alert">{error}</p>}

      <div className="curriculum-units-heading">
        <h3>Units</h3>
        <p className="progress-note">Expand a unit to see topic and objective progress.</p>
      </div>
      {published.structure.units.map((unit, unitIndex) => {
        const objectiveIds = unit.topics.flatMap((topic) =>
          topic.objectives.map((objective) => objective.objective_id),
        )
        const unitTarget = firstDirectTarget(objectiveIds)
        const unitSummary = summarizeObjectiveGoals(objectiveIds, progressByObjective)

        const milestone = unitMilestones.find((item) => item.unit_id === unit.unit_id)
        return (
          <details className="curriculum-unit" key={unit.unit_id} open={unitIndex === 0}>
            <summary>
              <span>{unit.title}{milestone && ` · Target: ${milestone.target_date}`}</span>
              {progress && <ObjectiveProgressDistribution summary={unitSummary} compact />}
            </summary>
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
              const topicObjectiveIds = topic.objectives.map((objective) => objective.objective_id)
              const topicTarget = firstDirectTarget(topicObjectiveIds)
              const topicSummary = summarizeObjectiveGoals(topicObjectiveIds, progressByObjective)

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
                  {progress && <ObjectiveProgressDistribution summary={topicSummary} compact />}

                  <ul className="curriculum-objectives">
                    {topic.objectives.map((objective) => {
                      const result = progressByObjective.get(objective.objective_id)

                      return (
                        <li key={objective.objective_id}>
                          <div className="objective-progress-heading">
                            <strong>{objective.title}</strong>
                            {progress && <ObjectiveGoalBadge progress={objectiveGoalProgress(result)} />}
                          </div>

                          {showHistory && (
                            <button className="text-button study-launch"
                              onClick={() => setStudy({ objectiveId: objective.objective_id })}>
                              Study objective
                            </button>
                          )}
                          {result?.direct_skill_progress.map((mapping) => (
                            <SkillProgress
                              key={mapping.mapping_id}
                              mapping={mapping}
                              alignment="Direct"
                              onPractice={showHistory ? () => setPractice({
                                objectiveId: objective.objective_id,
                                objectiveTitle: objective.title,
                                skillId: mapping.skill_id,
                                skillCode: mapping.skill_code,
                                alignment: 'Direct',
                              }) : undefined}
                            />
                          ))}

                          {result?.partial_skill_progress.map((mapping) => (
                            <SkillProgress
                              key={mapping.mapping_id}
                              mapping={mapping}
                              alignment="Partial"
                              onPractice={showHistory ? () => setPractice({
                                objectiveId: objective.objective_id,
                                objectiveTitle: objective.title,
                                skillId: mapping.skill_id,
                                skillCode: mapping.skill_code,
                                alignment: 'Partial',
                              }) : undefined}
                            />
                          ))}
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
