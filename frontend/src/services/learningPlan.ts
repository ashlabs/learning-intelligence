import type {
  CurriculumProgress,
  LearnerSkillProgress,
  LearningPacePrediction,
  PublishedCurriculum,
  UnitMilestone,
} from './api'
import type { PracticeTarget } from '../components/PracticePanel'

export interface PlanCandidate {
  target: PracticeTarget
  unitTitle: string
  topicTitle: string
  milestone: string | null
  state: LearnerSkillProgress | null
  order: number
}

export interface PlanCandidates {
  pending: PlanCandidate[]
  supportedSkillCount: number
  attainedSkillCount: number
}

export type PlanAction = 'support_first' | 'gather_evidence' | 'practice_3' | 'practice_5' | 'practice_review'

export interface LearningPlanItem extends PlanCandidate {
  action: PlanAction
  opportunities: number
  rationale: string
  probabilities: NonNullable<LearningPacePrediction['probabilities']> | null
  predictionStatus: string
}

function compareMilestone(a: PlanCandidate, b: PlanCandidate) {
  return (a.milestone ?? '9999-12-31').localeCompare(b.milestone ?? '9999-12-31')
}

export function buildPlanCandidates(
  published: PublishedCurriculum,
  progress: CurriculumProgress,
  milestones: UnitMilestone[],
): PlanCandidates {
  if (
    progress.curriculum_id !== published.curriculum.curriculum_id ||
    progress.curriculum_revision !== published.curriculum.draft_revision
  ) {
    throw new Error('Curriculum progress revision mismatch.')
  }

  const byObjective = new Map(progress.objectives.map((objective) => [objective.objective_id, objective]))
  const bySkill = new Map<string, PlanCandidate>()
  const milestoneByUnit = new Map(milestones.map((milestone) => [milestone.unit_id, milestone.target_date]))
  let order = 0

  for (const unit of published.structure.units) {
    for (const topic of unit.topics) {
      for (const objective of topic.objectives) {
        const result = byObjective.get(objective.objective_id)
        if (!result) continue
        for (const [alignment, mappings] of [
          ['Direct', result.direct_skill_progress],
          ['Partial', result.partial_skill_progress],
        ] as const) {
          for (const mapping of mappings) {
            const candidate: PlanCandidate = {
              target: {
                objectiveId: objective.objective_id,
                objectiveTitle: objective.title,
                skillId: mapping.skill_id,
                skillCode: mapping.skill_code,
                alignment,
              },
              unitTitle: unit.title,
              topicTitle: topic.title,
              milestone: milestoneByUnit.get(unit.unit_id) ?? null,
              state: mapping.state,
              order: order++,
            }
            const previous = bySkill.get(mapping.skill_id)
            // Use one canonical skill target, preferring direct alignment and
            // then the earliest educator milestone among equivalent alignments.
            if (
              !previous ||
              (previous.target.alignment === 'Partial' && alignment === 'Direct') ||
              (previous.target.alignment === alignment && compareMilestone(candidate, previous) < 0)
            ) {
              bySkill.set(mapping.skill_id, candidate)
            }
          }
        }
      }
    }
  }

  const pending = [...bySkill.values()].filter((candidate) => !candidate.state?.criterion_attained_at)
  return {
    pending,
    supportedSkillCount: bySkill.size,
    attainedSkillCount: bySkill.size - pending.length,
  }
}

function validProbabilities(
  candidate: PlanCandidate,
  prediction?: LearningPacePrediction | null,
): LearningPlanItem['probabilities'] {
  const probabilities = prediction?.probabilities
  if (
    !candidate.state ||
    prediction?.status !== 'available' ||
    prediction.skill_code !== candidate.target.skillCode ||
    prediction.state_revision !== candidate.state.revision ||
    !probabilities ||
    !Number.isFinite(probabilities.within_3) ||
    !Number.isFinite(probabilities.within_5) ||
    probabilities.within_3 < 0 ||
    probabilities.within_5 > 1 ||
    probabilities.within_3 > probabilities.within_5
  ) {
    return null
  }
  return probabilities
}

export function planForCandidate(
  candidate: PlanCandidate,
  prediction?: LearningPacePrediction | null,
): LearningPlanItem {
  const probabilities = validProbabilities(candidate, prediction)

  // Match the existing orchestration policy thresholds. The windows are
  // planning check-ins, never promises of attainment or elapsed time.
  if (probabilities && probabilities.within_5 < 0.50) {
    return {
      ...candidate,
      action: 'support_first',
      opportunities: 3,
      probabilities,
      predictionStatus: 'Prediction-informed',
      rationale: 'The estimated chance within five eligible opportunities is below 50%. Review supporting material or work with the tutor before fresh independent practice.',
    }
  }
  if (probabilities) {
    const shortWindow = probabilities.within_3 >= 0.75
    return {
      ...candidate,
      action: shortWindow ? 'practice_3' : 'practice_5',
      opportunities: shortWindow ? 3 : 5,
      probabilities,
      predictionStatus: 'Prediction-informed',
      rationale: shortWindow
        ? 'The three-opportunity estimate is at least 75%. Use a short practice window, then review your progress.'
        : 'Practice and reassess after a five-opportunity window; the estimate does not guarantee goal attainment.',
    }
  }

  const eligible = candidate.state?.eligible_opportunity_count ?? 0
  const reason = prediction?.status === 'available' ? 'Prediction is not current for this evidence.'
    : prediction?.reason === 'unsupported_skill' ? 'This skill is outside the predictive model coverage.'
    : prediction?.reason === 'latest_evidence_ineligible' ? 'The latest evidence was not eligible for prediction.'
    : prediction?.status === 'unavailable' || prediction === null ? 'A pace estimate is currently unavailable.'
    : 'No current pace estimate.'
  if (eligible < 3 && prediction?.reason !== 'unsupported_skill' && prediction?.status !== 'unavailable') {
    return {
      ...candidate,
      action: 'gather_evidence',
      opportunities: Math.max(1, 3 - eligible),
      probabilities: null,
      predictionStatus: 'Evidence-based',
      rationale: 'Collect fresh independent responses to establish a practice record. A prediction requires at least three eligible opportunities and a supported skill.',
    }
  }
  return {
    ...candidate,
    action: 'practice_review',
    opportunities: 3,
    probabilities: null,
    predictionStatus: 'Evidence-based',
    rationale: `${reason} Continue practice with the existing adaptive service and review your evidence afterward.`,
  }
}

const ACTION_PRIORITY: Record<PlanAction, number> = {
  support_first: 0,
  gather_evidence: 1,
  practice_3: 2,
  practice_5: 3,
  practice_review: 4,
}

export function buildLearningPlan(
  candidates: PlanCandidate[],
  predictions: ReadonlyMap<string, LearningPacePrediction | null>,
): LearningPlanItem[] {
  return candidates.map((candidate) => planForCandidate(candidate, predictions.get(candidate.target.skillCode)))
    .sort((a, b) =>
      Number(a.target.alignment !== 'Direct') - Number(b.target.alignment !== 'Direct') ||
      compareMilestone(a, b) ||
      ACTION_PRIORITY[a.action] - ACTION_PRIORITY[b.action] ||
      a.order - b.order,
    )
}

// A review window tracks newly eligible opportunities for the canonical skill,
// not question count, correct answers, session length or time spent.
export interface PracticeWindow {
  target: PracticeTarget
  baselineEligibleOpportunities: number
  opportunities: number
}

export function practiceWindowFor(item: LearningPlanItem): PracticeWindow {
  return {
    target: item.target,
    baselineEligibleOpportunities: item.state?.eligible_opportunity_count ?? 0,
    opportunities: item.opportunities,
  }
}

export function practiceWindowProgress(window: PracticeWindow, state: LearnerSkillProgress | null) {
  const eligible = state?.eligible_opportunity_count ?? 0
  if (eligible < window.baselineEligibleOpportunities) {
    throw new Error('Eligible practice evidence changed. Refresh the learning plan.')
  }
  const completed = eligible - window.baselineEligibleOpportunities
  const attained = Boolean(state?.criterion_attained_at)
  return {
    completed,
    attained,
    reviewReady: attained || completed >= window.opportunities,
  }
}
