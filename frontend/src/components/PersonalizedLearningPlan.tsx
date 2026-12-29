import { useEffect, useMemo, useState } from 'react'
import { loadLearningPace } from '../services/api'
import type {
  CurriculumProgress,
  LearningPacePrediction,
  PublishedCurriculum,
  UnitMilestone,
} from '../services/api'
import { buildLearningPlan, buildPlanCandidates, practiceWindowFor } from '../services/learningPlan'
import type { LearningPlanItem, PracticeWindow } from '../services/learningPlan'
import type { PracticeTarget } from './PracticePanel'

const ACTION_LABELS = {
  support_first: 'Review and guided practice',
  gather_evidence: 'Build learning evidence',
  practice_3: 'Focused practice',
  practice_5: 'Extended practice',
  practice_review: 'Practice and review',
}

function PlanItem({
  item,
  onPractice,
  onStudy,
}: {
  item: LearningPlanItem
  onPractice: (target: PracticeTarget, window: PracticeWindow) => void
  onStudy: (target: PracticeTarget, window: PracticeWindow) => void
}) {
  return (
    <article className="learning-plan-item">
      <div className="learning-plan-item-title">
        <div>
          <h4>{item.target.objectiveTitle}</h4>
          <p className="progress-note">
            {item.unitTitle} · {item.topicTitle} · {item.target.skillCode}
            {' · '}{item.target.alignment === 'Direct' ? 'Direct skill' : 'Related skill'}
          </p>
        </div>
        <span className={`learning-plan-kind${item.probabilities ? ' learning-plan-kind-predicted' : ''}`}>
          {item.predictionStatus}
        </span>
      </div>
      {item.milestone && <p className="progress-note">Educator milestone: {item.milestone}</p>}
      <div className="learning-plan-window">
        <strong>{ACTION_LABELS[item.action]}</strong>
        <span>Review after <strong>{item.opportunities}</strong> eligible practice
          {item.opportunities === 1 ? ' opportunity' : ' opportunities'}</span>
      </div>
      {item.probabilities && (
        <div className="learning-plan-predictions">
          <span className="progress-note">Estimated chance of first practice goal attainment</span>
          <div className="learning-plan-horizons">
            <div><strong>{Math.round(item.probabilities.within_3 * 100)}%</strong> within 3 opportunities</div>
            <div><strong>{Math.round(item.probabilities.within_5 * 100)}%</strong> within 5 opportunities</div>
          </div>
        </div>
      )}
      <p className="learning-plan-rationale">{item.rationale}</p>
      <div className="study-actions">
        <button className="secondary-button" onClick={() => onStudy(item.target, practiceWindowFor(item))}>
          Study first
        </button>
        <button className="secondary-button" onClick={() => onPractice(item.target, practiceWindowFor(item))}>
          {item.action === 'support_first' ? 'Open guided practice' : 'Start recommended practice'}
        </button>
      </div>
    </article>
  )
}

export function PersonalizedLearningPlan({
  learnerId,
  published,
  progress,
  milestones,
  onPractice,
  onStudy,
  onRefresh,
}: {
  learnerId: string
  published: PublishedCurriculum
  progress: CurriculumProgress
  milestones: UnitMilestone[]
  onPractice: (target: PracticeTarget, window: PracticeWindow) => void
  onStudy: (target: PracticeTarget, window: PracticeWindow) => void
  onRefresh: () => void
}) {
  const candidates = useMemo(
    () => buildPlanCandidates(published, progress, milestones),
    [published, progress, milestones],
  )
  const [predictions, setPredictions] = useState<Map<string, LearningPacePrediction | null>>(new Map())
  const [loading, setLoading] = useState(true)
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    let cancelled = false
    // No prediction requests for already attained goals.
    Promise.all(candidates.pending.map(async ({ target }) => {
      try {
        return [target.skillCode, await loadLearningPace(learnerId, target.skillCode)] as const
      } catch {
        return [target.skillCode, null] as const
      }
    })).then((results) => {
      if (!cancelled) {
        setPredictions(new Map(results))
        setLoading(false)
      }
    })
    return () => { cancelled = true }
  }, [learnerId, candidates])

  const plan = buildLearningPlan(candidates.pending, predictions)
  const visible = expanded ? plan : plan.slice(0, 3)

  return (
    <section className="personalized-learning-plan" aria-label="Personalized learning plan">
      <div className="learning-plan-heading">
        <h3>Your learning plan</h3>
        <button className="text-button" onClick={onRefresh}>Refresh plan</button>
      </div>
      <p className="progress-note">
        Plan priorities use direct alignment, educator milestones and learning evidence.
        Practice windows are check-ins, not guaranteed mastery targets or study sessions.
      </p>
      {loading && plan.length > 0 && <p className="progress-note" role="status">Updating pace estimates…</p>}
      {candidates.supportedSkillCount === 0 ? (
        <p>No supported skill mappings are available for this curriculum.</p>
      ) : plan.length === 0 ? (
        <p className="criterion-attained">
          All {candidates.attainedSkillCount} mapped canonical skill practice goals have been reached.
          Continue review or reassessment when needed.
        </p>
      ) : (
        <>
          <p className="progress-note">{plan.length} practice {plan.length === 1 ? 'goal' : 'goals'} remaining
            {' · '}{candidates.attainedSkillCount} already reached</p>
          <div className="learning-plan-list">
            {visible.map((item) => <PlanItem key={item.target.skillId} item={item} onPractice={onPractice} onStudy={onStudy} />)}
          </div>
          {plan.length > 3 && (
            <button className="text-button learning-plan-more" onClick={() => setExpanded((value) => !value)}>
              {expanded ? 'Show fewer targets' : `Show all ${plan.length} practice targets`}
            </button>
          )}
        </>
      )}
    </section>
  )
}
