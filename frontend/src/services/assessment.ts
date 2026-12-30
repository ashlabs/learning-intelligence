import { apiRequest } from './api'
import type { ClassAssignmentScope, PublishedCurriculum } from './api'

export type OwnedCurriculum = PublishedCurriculum['curriculum']

export interface AssessmentItem {
    item_id: string
    objective_id: string
    difficulty: 'foundational' | 'standard' | 'advanced'
    origin: 'instructor_provided' | 'ai_generated'
    status: 'draft' | 'validated' | 'rejected' | 'retired'
    question_content: {
        prompt: string
        instructions: string[]
    } | null
    verification_metadata: {
        reason: string
        classification_skill_code?: string
        alignment_type?: 'direct' | 'partial'
    } | null
    skill_id: string | null
    question_type: QuestionType
    answer_specification: AnswerSpecification
    verification_specification: Record<string, string>
    source_references: SourceReference[]
}

export interface AssessmentItemPage {
    items: AssessmentItem[]
    total: number
    limit: number
    offset: number
}

export async function loadOwnedCurricula() {
    const result = await apiRequest<{ items: OwnedCurriculum[] }>(
        '/api/curriculum/v1/curricula?status=approved&limit=100',
    )

    return result.items
}

export function loadPublishedCurriculum(curriculumId: string) {
    return apiRequest<AuthoringCurriculum>(
        `/api/curriculum/v1/curricula/${curriculumId}/published`,
    )
}

export function loadAssessmentItems(
    curriculumId: string,
    revision: number,
    offset = 0,
) {
    const query = new URLSearchParams({
        curriculum_id: curriculumId,
        curriculum_revision: String(revision),
        limit: '50',
        offset: String(offset),
    })

    return apiRequest<AssessmentItemPage>(
        `/api/assessment/v1/assessment-items?${query}`,
    )
}

export type QuestionType =
    | 'numeric'
    | 'mathematical_expression'
    | 'multiple_choice'

export interface MathResponse {
    value: string
    unit: string | null
}

export interface AnswerSpecification {
    rules?: {
        required_format?: string | null
        rounding_places?: number | null
        require_simplified_fraction?: boolean
        allow_expression?: boolean
    }
    proposed_answer?: MathResponse | null
    choices?: { choice_id: string; response: MathResponse }[]
    proposed_correct_choice_id?: string | null
}

export interface SourceReference {
    source_id: string
    segment_id: string
}

export interface AuthoringCurriculum extends PublishedCurriculum {
    skill_mappings: {
        objectives: {
            objective_id: string
            title: string
            resolution_status: string
            mappings: {
                skill_id: string
                skill_code: string
                skill_status: string
                alignment_type: string
                review_status: string
            }[]
        }[]
    }
}

export interface AssessmentDraft {
    curriculum_id: string
    curriculum_revision: number
    objective_id: string
    skill_id: string
    difficulty: AssessmentItem['difficulty']
    candidate: AnswerSpecification & {
        question_type: QuestionType
        problem: Record<string, string>
    }
    source_references: SourceReference[]
}

const ITEM_PATH = '/api/assessment/v1/assessment-items'

export function saveAssessmentItem(
  draft: AssessmentDraft,
  itemId?: string,
) {
  return apiRequest<AssessmentItem>(
    itemId ? `${ITEM_PATH}/${itemId}` : ITEM_PATH,
    {
      method: itemId ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(draft),
    },
  )
}

export function verifyAssessmentItem(itemId: string) {
  return apiRequest<AssessmentItem>(
    `${ITEM_PATH}/${itemId}/verify`,
    { method: 'POST' },
  )
}

export function retireAssessmentItem(itemId: string) {
  return apiRequest<AssessmentItem>(
    `${ITEM_PATH}/${itemId}/retire`,
    { method: 'POST' },
  )
}

export interface PresentationScope {
  learnerId: string
  contextId: string
  associationId: string
}

export interface AssessmentPresentation {
  presentation_id: string
  item_id: string
  difficulty: AssessmentItem['difficulty']
  question_type: QuestionType
  status: 'active' | 'completed'
  question_content: {
    prompt: string
    instructions: string[]
    choices: { choice_id: string; text: string }[]
    required_unit: string | null
  }
}

export type LearnerAnswer =
  | MathResponse
  | { choice_id: string }

export interface AssessmentAttempt {
  assessment_attempt_id: string
  grading_status: 'verified' | 'invalid' | 'unverifiable'
  grading_reason: string
  is_correct: boolean | null
  assistance_status: 'independent' | 'assisted' | 'unknown'
  evidence_status: 'pending' | 'submitted' | 'not_eligible'
  evidence_error_code: string | null
  interaction_id: string | null
}

export interface AssistanceEvent {
  assistance_id: string
  assistance_type: string
  sequence_number: number
  content: {
    message: string
    steps: string[]
    reveals_solution: boolean
  }
}

function presentationPath(scope: PresentationScope) {
  return (
    `/api/assessment/v1/learners/${scope.learnerId}` +
    `/contexts/${scope.contextId}` +
    `/curriculum-associations/${scope.associationId}` +
    '/assessment-presentations'
  )
}

export interface PracticeHistoryEntry {
  assessment_attempt_id: string
  activity_type: 'practice' | 'reassessment' | 'diagnostic'
  curriculum_revision: number
  objective_id: string
  skill_id: string | null
  question_content: AssessmentPresentation['question_content']
  submitted_answer: LearnerAnswer
  grading_status: AssessmentAttempt['grading_status']
  is_correct: boolean | null
  assistance_status: AssessmentAttempt['assistance_status']
  presentation_status: AssessmentPresentation['status']
  submitted_at: string
  solution_steps: string[]
}

export interface PracticeHistoryPage {
  entries: PracticeHistoryEntry[]
  has_more: boolean
}

export function loadPracticeHistory(scope: PresentationScope, offset: number, limit: number) {
  const query = new URLSearchParams({
    offset: String(offset),
    limit: String(limit),
  })

  return apiRequest<PracticeHistoryPage>(`${presentationPath(scope)}?${query}`)
}

function postRequest<T>(path: string, body: object) {
  return apiRequest<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function startPractice(
  scope: PresentationScope,
  request: {
    curriculum_revision: number
    objective_id: string
    skill_id: string
    difficulty: AssessmentItem['difficulty']
    activity_type: 'practice'
    allow_repeat: boolean
  },
) {
  return postRequest<AssessmentPresentation>(
    presentationPath(scope),
    request,
  )
}

export function submitPracticeAnswer(
  scope: PresentationScope,
  presentationId: string,
  attemptId: string,
  answer: LearnerAnswer,
) {
  return postRequest<AssessmentAttempt>(
    `${presentationPath(scope)}/${presentationId}/attempts`,
    {
      assessment_attempt_id: attemptId,
      answer,
    },
  )
}

export function requestPracticeAssistance(
  scope: PresentationScope,
  presentationId: string,
  assistanceId: string,
) {
  return postRequest<AssistanceEvent>(
    `${presentationPath(scope)}/${presentationId}/assistance`,
    { assistance_id: assistanceId },
  )
}

export function retryPracticeEvidence(
  scope: PresentationScope,
  presentationId: string,
  attemptId: string,
) {
  return apiRequest<AssessmentAttempt>(
    `${presentationPath(scope)}/${presentationId}/attempts/${attemptId}/evidence`,
    { method: 'POST' },
  )
}

export interface TutorTurn {
  request_id: string
  learner_response: string | null
  evaluation: 'correct' | 'incorrect' | 'unrecognized' | null
  action: string
  message: string
  question: string | null
  decision_source: 'model' | 'deterministic'
  model: string | null
}

export interface TutorSession {
  presentation_id: string
  status: 'active' | 'ready_for_answer'
  turns: TutorTurn[]
}

export function requestPracticeTutoring(
  scope: PresentationScope,
  presentationId: string,
  requestId: string,
  expectedTurn: number,
  response: string | null,
) {
  return postRequest<TutorSession>(
    `${presentationPath(scope)}/${presentationId}/tutor`,
    {
      request_id: requestId,
      expected_turn: expectedTurn,
      response,
    },
  )
}

export interface AssignedCheckTarget {
  objective_id: string
  objective_title: string
  skill_id: string
  skill_code: string
  alignment: 'direct' | 'partial'
  outcome: 'correct' | 'incorrect' | 'unassessed'
  evidence_pending: boolean
}

export interface AssignedCheck {
  check_id: string
  title: string
  curriculum_revision: number
  assigned_at: string
  closed_at: string | null
  current_revision: boolean
  checked: number
  correct: number
  targets: AssignedCheckTarget[]
}

function checkPath(scope: PresentationScope) {
  return `/api/assessment/v1/learners/${scope.learnerId}/contexts/${scope.contextId}/curriculum-associations/${scope.associationId}`
}

function schoolCheckQuery(scope: ClassAssignmentScope) {
  return new URLSearchParams({ school_id: scope.schoolId, class_id: scope.classId, role: scope.role })
}

export function loadAssignedChecks(scope: PresentationScope) {
  return apiRequest<AssignedCheck[]>(`${checkPath(scope)}/assigned-checks`)
}

export function loadParentChecks(scope: PresentationScope) {
  return apiRequest<AssignedCheck[]>(`${checkPath(scope)}/parent-checks`)
}

export function loadSchoolChecks(staff: ClassAssignmentScope, scope: PresentationScope) {
  return apiRequest<AssignedCheck[]>(`${checkPath(scope)}/school-checks?${schoolCheckQuery(staff)}`)
}

export function assignSchoolCheck(staff: ClassAssignmentScope, scope: PresentationScope, title: string, revision: number) {
  return postRequest<AssignedCheck>(`${checkPath(scope)}/school-checks?${schoolCheckQuery(staff)}`,
    { title, curriculum_revision: revision })
}

export function closeSchoolCheck(staff: ClassAssignmentScope, scope: PresentationScope, checkId: string) {
  return postRequest<AssignedCheck>(`${checkPath(scope)}/school-checks/${checkId}/close?${schoolCheckQuery(staff)}`, {})
}
