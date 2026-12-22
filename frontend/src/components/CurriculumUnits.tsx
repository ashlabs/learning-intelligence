import { useEffect, useState } from 'react'
import { loadCurriculumProgress } from '../services/api'
import type {
  CurriculumProgress,
  MappedSkillProgress,
  PublishedCurriculum,
} from '../services/api'
import { LearningPace } from './LearningPace'
import { PracticePanel } from './PracticePanel'
import type { PracticeTarget } from './PracticePanel'

interface Props {
  learnerId: string
  contextId: string
  associationId: string
  published: PublishedCurriculum
}

function SkillProgress({
  learnerId,
  mapping,
  alignment,
  onPractice,
}: {
  learnerId: string
  mapping: MappedSkillProgress
  alignment: 'Direct' | 'Partial'
  onPractice: () => void
}) {
  const state = mapping.state

  return (
    <div className="skill-progress">
      <strong>{mapping.skill_code}</strong>
      <span>{alignment} mapping</span>

      {state === null ? (
        <span>No recorded evidence</span>
      ) : (
        <>
          <span>
            All verified correct responses:{' '}
            {state.correct_evidence_count}/
            {state.total_evidence_count}
          </span>
          <span>
            Independent correct responses:{' '}
            {state.independent_correct_count}/
            {state.independent_evidence_count}
          </span>
          <span
            className={
              state.criterion_attained_at
                ? 'criterion-attained'
                : undefined
            }
          >
            {state.criterion_attained_at
              ? 'Skill criterion attained'
              : 'Skill criterion not yet attained'}
          </span>
        </>
      )}
      <LearningPace
        learnerId={learnerId}
        skillCode={mapping.skill_code}
        stateRevision={state?.revision ?? null}
      />
      <button
        className="secondary-button practice-launch"
        onClick={onPractice}
      >
        Practice
      </button>
    </div>
  )
}

export function CurriculumUnits({
  learnerId,
  contextId,
  associationId,
  published,
}: Props) {
  const [progress, setProgress] =
    useState<CurriculumProgress | null>(null)

  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [refresh, setRefresh] = useState(0)

  const curriculumId = published.curriculum.curriculum_id
  const revision = published.curriculum.draft_revision
  const [practice, setPractice] = useState<PracticeTarget | null>(null)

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

  if (practice) {
    return (
      <PracticePanel
        scope={{ learnerId, contextId, associationId }}
        revision={revision}
        target={practice}
        onBack={() => {
          setPractice(null)
          setLoading(true)
          setProgress(null)
          setError(null)
          setRefresh((previous) => previous + 1)
        }}
      />
    )
  }

  return (
    <>
      {loading && <p>Loading learner progress…</p>}
      {error && <p role="alert">{error}</p>}

      {published.structure.units.map((unit) => (
        <details className="curriculum-unit" key={unit.unit_id}>
          <summary>{unit.title}</summary>

          {unit.topics.map((topic) => (
            <div className="curriculum-topic" key={topic.topic_id}>
              <h4>{topic.title}</h4>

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
                          No approved canonical skill mapping
                        </p>
                      )}

                      {result?.direct_skill_progress.map((mapping) => (
                        <SkillProgress
                          key={mapping.mapping_id}
                          mapping={mapping}
                          alignment="Direct"
                          learnerId={learnerId}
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
                          learnerId={learnerId}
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
                          Progress not available for this objective
                        </p>
                      )}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </details>
      ))}
    </>
  )
}