import { useEffect, useState } from 'react'
import { loadCurriculumProgress } from '../services/api'
import { objectiveGoalProgress, summarizeObjectiveGoals } from '../services/progressSummary'
import { objectiveIdsForSelection } from '../services/curriculumNavigation'
import type { NavigationSelection } from '../services/curriculumNavigation'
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
import { loadAssignedChecks } from '../services/assessment'
import { actionableHomeCheck } from '../services/learnerHome'
import type { ActivityRoute } from '../services/workspaceRoutes'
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
  activity?: ActivityRoute | null
  autoStartPractice?: boolean
  practiceWindow?: PracticeWindow
  onNavigateActivity?: (activity: ActivityRoute | null, window?: PracticeWindow, selection?: NavigationSelection) => void
  navigationSelection?: NavigationSelection
  onProgressChange?: (associationId: string, progress: CurriculumProgress | null) => void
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
  navigationSelection, onProgressChange, activity, practiceWindow, onNavigateActivity, autoStartPractice,
}: Props) {
  const [progress, setProgress] =
    useState<CurriculumProgress | null>(null)

  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [refresh, setRefresh] = useState(0)
  const [practiceStarted, setPracticeStarted] = useState(Boolean(autoStartPractice))
  const [assignedCheck, setAssignedCheck] = useState<AssignedCheck | null>(null)
  const [checkPending, setCheckPending] = useState(activity?.kind === 'assigned-check')
  const [launchError, setLaunchError] = useState<string | null>(null)
  const curriculumId = published.curriculum.curriculum_id
  const revision = published.curriculum.draft_revision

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

  useEffect(() => {
    onProgressChange?.(associationId, progress)
  }, [associationId, progress, onProgressChange])

  // A URL contains identifiers only; assigned checks are always refreshed from the
  // authorized learner association and checked for the current revision.
  const checkId = activity?.kind === 'assigned-check' ? activity.checkId : null
  useEffect(() => {
    if (!showHistory || !checkId) return
    let cancelled = false
    loadAssignedChecks({ learnerId, contextId, associationId }).then((checks) => {
      if (cancelled) return
      const check = checks.find((item) => item.check_id === checkId && actionableHomeCheck(item, revision))
      if (check) setAssignedCheck(check)
      else setLaunchError('This assigned check is no longer open for the current revision.')
    }).catch(() => {
      if (!cancelled) setLaunchError('Unable to refresh your assigned check. Please try again.')
    }).finally(() => { if (!cancelled) setCheckPending(false) })
    return () => { cancelled = true }
  }, [showHistory, checkId, learnerId, contextId, associationId, revision])

  const showWholeCurriculum = !navigationSelection || navigationSelection.kind === 'curriculum'
  const selectedObjectiveIds = new Set(objectiveIdsForSelection(published, navigationSelection))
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

  function launchPractice(target: PracticeTarget, window?: PracticeWindow, assessment?: 'unit' | 'topic', selection?: NavigationSelection) {
    onNavigateActivity?.({ kind: 'practice', objectiveId: target.objectiveId, skillId: target.skillId,
      alignment: target.alignment, assessment }, window, selection)
  }

  function launchStudy(objectiveId: string, skillId?: string, window?: PracticeWindow) {
    onNavigateActivity?.({ kind: 'study', objectiveId, skillId }, window)
  }

  function closeActivity() { onNavigateActivity?.(null) }

  const historyOpen = showHistory && activity?.kind === 'history'
  const diagnosticOpen = showHistory && (activity?.kind === 'diagnostic' || activity?.kind === 'assigned-check')
  const study = showHistory && activity?.kind === 'study' ? activity : null
  const requestedPractice = showHistory && activity?.kind === 'practice' ? activity : null
  // Reconstruct every practice target from scope-checked progress, not query
  // metadata. This also rejects stale or unsupported mappings after revision.
  const mapping = requestedPractice && (requestedPractice.alignment === 'Direct'
    ? progressByObjective.get(requestedPractice.objectiveId)?.direct_skill_progress
    : progressByObjective.get(requestedPractice.objectiveId)?.partial_skill_progress
  )?.find((item) => item.skill_id === requestedPractice.skillId)
  const practice = requestedPractice && mapping && objectiveTitles[requestedPractice.objectiveId] ? {
    objectiveId: requestedPractice.objectiveId, objectiveTitle: objectiveTitles[requestedPractice.objectiveId],
    skillId: mapping.skill_id, skillCode: mapping.skill_code, alignment: requestedPractice.alignment,
  } : null
  const validWindow = practiceWindow && (practice
    ? practiceWindow.target.objectiveId === practice.objectiveId && practiceWindow.target.skillId === practice.skillId &&
      practiceWindow.target.alignment === practice.alignment
    : study && practiceWindow.target.objectiveId === study.objectiveId && practiceWindow.target.skillId === study.skillId)
    ? practiceWindow : undefined
  const scopeTitle = requestedPractice?.assessment === navigationSelection?.kind && practice &&
    selectedObjectiveIds.has(practice.objectiveId) ? published.structure.units.flatMap((unit) =>
      navigationSelection?.kind === 'unit' ? [{ id: unit.unit_id, title: unit.title }]
        : unit.topics.map((topic) => ({ id: topic.topic_id, title: topic.title })))
      .find((item) => item.id === navigationSelection?.id)?.title : undefined

  if (showHistory && activity && (loading || checkPending)) return <p role="status">Preparing your activity…</p>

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
        preferredSkillId={study.skillId}
        onBack={closeActivity}
        onHistory={() => onNavigateActivity?.({ kind: 'history' })}
        onPractice={(target) => launchPractice(target, validWindow?.target.skillId === target.skillId ? validWindow : undefined)}
      />
    )
  }

  const diagnosticPlan = assignedCheck ? assignedCheckPlan(assignedCheck, revision) : activity?.kind === 'assigned-check' ? null : progress ? buildDiagnosticPlan(progress, published) : null
  if (diagnosticOpen && diagnosticPlan) {
    return (
      <DiagnosticPanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        plan={diagnosticPlan}
        assignedTitle={assignedCheck?.title}
        onBack={closeActivity}
        onPractice={(target) => launchPractice(target)}
      />
    )
  }

  if (practice && (!requestedPractice?.assessment || scopeTitle)) {
    if (!practiceStarted) return <section>
      <h3>{practice.objectiveTitle}</h3>
      <p>Start a new practice activity. Previously submitted verified answers remain recorded; an unfinished question is not restored from the URL.</p>
      <button className="primary-button" onClick={() => setPracticeStarted(true)}>Start practice</button>
      <button className="text-button" onClick={closeActivity}>Return to curriculum</button>
    </section>
    return (
      <PracticePanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        target={practice}
        practiceWindow={validWindow}
        assessmentScope={scopeTitle ? requestedPractice?.assessment : undefined}
        assessmentTitle={scopeTitle}
        onBack={closeActivity}
      />
    )
  }

  if (historyOpen) {
    return (
      <PracticeHistory
        scope={{ learnerId, contextId, associationId }}
        objectiveTitles={objectiveTitles}
        targetForEntry={targetForEntry}
        onBack={closeActivity}
        onPractice={(target) => launchPractice(target)}
      />
    )
  }

  if (showHistory && activity) return <>
    <p className="error-message" role="alert">{launchError ?? error ?? 'This activity is not available for the current curriculum revision.'}</p>
    <button className="text-button" onClick={closeActivity}>Return to curriculum</button>
  </>

  return (
    <>
      {launchError && <p className="error-message" role="alert">{launchError}</p>}
      {showHistory && showWholeCurriculum && (
        <div className="curriculum-actions">
          <button className="primary-button" disabled={!diagnosticPlan?.targets.length}
            onClick={() => onNavigateActivity?.({ kind: 'diagnostic' })}>
            Take diagnostic assessment
          </button>
          <button className="secondary-button" onClick={() => onNavigateActivity?.({ kind: 'history' })}>
            Learning history
          </button>
        </div>
      )}

      {showHistory && showWholeCurriculum && <AssignedChecks scope={{ learnerId, contextId, associationId }} revision={revision}
        onStart={(check) => onNavigateActivity?.({ kind: 'assigned-check', checkId: check.check_id })} />}

      {progress && showWholeCurriculum && (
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

      {showHistory && showWholeCurriculum && progress && (
        <PersonalizedLearningPlan
          learnerId={learnerId}
          published={published}
          progress={progress}
          milestones={unitMilestones}
          onPractice={(target, window) => launchPractice(target, window)}
          onStudy={(target, window) => launchStudy(target.objectiveId, target.skillId, window)}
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
        <h3>{showWholeCurriculum ? 'Units' : 'Selected curriculum content'}</h3>
        {showWholeCurriculum && <p className="progress-note">Expand a unit to see topic and objective progress.</p>}
      </div>
      {published.structure.units.filter((unit) => showWholeCurriculum ||
        unit.topics.some((topic) => topic.objectives.some((objective) => selectedObjectiveIds.has(objective.objective_id))),
      ).map((unit, unitIndex) => {
        const objectiveIds = unit.topics.flatMap((topic) =>
          topic.objectives.map((objective) => objective.objective_id),
        )
        const unitTarget = firstDirectTarget(objectiveIds)
        const unitSummary = summarizeObjectiveGoals(objectiveIds, progressByObjective)

        const milestone = unitMilestones.find((item) => item.unit_id === unit.unit_id)
        return (
          <details className="curriculum-unit" key={unit.unit_id} open={!showWholeCurriculum || unitIndex === 0}>
            <summary>
              <span>{unit.title}{milestone && ` · Target: ${milestone.target_date}`}</span>
              {progress && <ObjectiveProgressDistribution summary={unitSummary} compact />}
            </summary>
            {showHistory && unitTarget && (
              <div className="scope-assessment-actions">
                <button
                  className="secondary-button"
                  onClick={() => launchPractice(unitTarget, undefined, 'unit', { kind: 'unit', id: unit.unit_id })}
                >
                  Assess unit
                </button>
              </div>
            )}

            {unit.topics.filter((topic) => showWholeCurriculum ||
              topic.objectives.some((objective) => selectedObjectiveIds.has(objective.objective_id))).map((topic) => {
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
                        onClick={() => launchPractice(topicTarget, undefined, 'topic', { kind: 'topic', id: topic.topic_id })}
                      >
                        Assess topic
                      </button>
                    )}
                  </div>
                  {progress && <ObjectiveProgressDistribution summary={topicSummary} compact />}

                  <ul className="curriculum-objectives">
                    {topic.objectives.filter((objective) => showWholeCurriculum || selectedObjectiveIds.has(objective.objective_id)).map((objective) => {
                      const result = progressByObjective.get(objective.objective_id)

                      return (
                        <li key={objective.objective_id}>
                          <div className="objective-progress-heading">
                            <strong>{objective.title}</strong>
                            {progress && <ObjectiveGoalBadge progress={objectiveGoalProgress(result)} />}
                          </div>

                          {showHistory && (
                            <button className="text-button study-launch"
                              onClick={() => launchStudy(objective.objective_id)}>
                              Study objective
                            </button>
                          )}
                          {result?.direct_skill_progress.map((mapping) => (
                            <SkillProgress
                              key={mapping.mapping_id}
                              mapping={mapping}
                              alignment="Direct"
                              onPractice={showHistory ? () => launchPractice({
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
                              onPractice={showHistory ? () => launchPractice({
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
