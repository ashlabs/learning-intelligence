import { apiRequest } from './api'
import type {
  AssessmentItem,
  AssessmentPresentation,
  PresentationScope,
  TutorSession,
} from './assessment'

export type ActivityMode =
  | 'adaptive'
  | 'diagnostic'
  | 'manual_practice'
  | 'study'
  | 'scope_reassessment'
  | 'objective_reassessment'

export interface LearningTarget {
  objective_id: string
  skill_id: string
  skill_code: string
  title: string
  alignment: 'direct' | 'partial'
}

export interface LearningAction {
  action_id: string
  action: string
  target: LearningTarget
  difficulty: AssessmentItem['difficulty'] | null
  rationale: string
  assessment_plan: LearningTarget[]
}

export interface GenerationFallback {
  from_difficulty: 'advanced'
  to_difficulty: 'standard'
  reason: string
  generation_job_id: string | null
}

export interface OrchestrationResult {
  observation: {
    outcome?: { presentation_id: string } | null
    pace: {
      status: string
      reason: string | null
      model_version: string | null
      probabilities: {
        within_3: number
        within_5: number
      } | null
    }
  }
  decision: {
    selected: LearningAction
    candidates: LearningAction[]
    decision_source: 'model' | 'deterministic'
    model: string | null
    prediction_used: boolean
  }
  execution_status: string
  message: string
  presentation: AssessmentPresentation | null
  generation_job_id: string | null
  fallback?: GenerationFallback
  tutor: TutorSession | null
  resources: {
    provider: string
    title: string
    url: string
    discovery_mode: string
  }[]
}

export function requestNextActivity(
  scope: PresentationScope,
  request: {
    request_id: string
    curriculum_revision: number
    objective_id: string
    skill_id: string
    presentation_id: string | null
    allow_repeat: boolean
    assessment_scope: 'topic' | 'unit'
    mode: ActivityMode
    requested_difficulty: AssessmentItem['difficulty']
  },
) {
  const path =
    `/api/orchestration/v1/learners/${scope.learnerId}` +
    `/contexts/${scope.contextId}` +
    `/curriculum-associations/${scope.associationId}/next-activity`

  return apiRequest<OrchestrationResult>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
}

export type GenerationProgress = Pick<
  OrchestrationResult,
  'execution_status' | 'message' | 'presentation' | 'fallback'
>

export function resumeGeneratedActivity(
  scope: PresentationScope,
  revision: number,
  recommendation: OrchestrationResult,
) {
  const selected = recommendation.decision.selected
  const jobId = recommendation.fallback?.generation_job_id ?? recommendation.generation_job_id
  const selectedDifficulty = recommendation.fallback?.to_difficulty ?? selected.difficulty

  if (!jobId || !selectedDifficulty) {
    throw new Error('No pending question generation.')
  }

  const path =
    `/api/orchestration/v1/learners/${scope.learnerId}` +
    `/contexts/${scope.contextId}` +
    `/curriculum-associations/${scope.associationId}/generated-activity/${jobId}`

  return apiRequest<GenerationProgress>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      curriculum_revision: revision,
      objective_id: selected.target.objective_id,
      skill_id: selected.target.skill_id,
      difficulty: selectedDifficulty,
      allow_standard_fallback:
        !recommendation.fallback &&
        selected.action === 'practice' &&
        selected.difficulty === 'advanced' &&
        recommendation.decision.candidates.some((candidate) =>
          candidate.action === 'practice' &&
          candidate.difficulty === 'standard' &&
          candidate.target.objective_id === selected.target.objective_id &&
          candidate.target.skill_id === selected.target.skill_id,
        ),
      previous_presentation_id:
        recommendation.observation.outcome?.presentation_id ?? null,
      activity_type:
        selected.action === 'diagnostic' ? 'diagnostic' :
          selected.action === 'reassessment' || selected.action === 'topic_reassessment'
            ? 'reassessment'
            : 'practice',
    }),
  })
}
