import { keycloak } from './auth'

export interface Learner {
  learner_id: string
  display_name: string
  timezone: string
  preferred_language: string
  status: 'active' | 'archived'
  created_at: string
  updated_at: string
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  responseMode: 'json' | 'no-content' = 'json',
): Promise<T> {
  if (!keycloak.authenticated) {
    throw new Error('Authentication required')
  }

  await keycloak.updateToken(30)

  if (!keycloak.token) {
    throw new Error('Unable to obtain an access token')
  }

  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${keycloak.token}`)
  headers.set('Accept', 'application/json')

  const response = await fetch(path, {
    ...options,
    headers,
    cache: 'no-store',
  })

  if (!response.ok) {
    let message = `API request failed (HTTP ${response.status})`
    if (response.headers.get('content-type')?.includes('application/json')) {
      const body = await response.json().catch(() => null) as {
        detail?: string | { message?: string }
      } | null
      const detail = body?.detail
      if (typeof detail === 'string') message = detail
      else if (detail && typeof detail.message === 'string') message = detail.message
    }
    throw new Error(message)
  }

  if (responseMode === 'no-content') {
    if (response.status !== 204) {
      throw new Error('Expected an empty API response')
    }
    return undefined as T
  }

  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('Unexpected API response format')
  }

  return response.json() as Promise<T>
}

export type LearnerRole = 'student' | 'parent'

export interface LearnerProfile extends Learner {
  access_roles: LearnerRole[]
}

interface LearnerAccess {
  learner_id: string
  account_id: string
  role: LearnerRole
  status: 'active' | 'revoked'
}

export function initializeAccount() {
  return apiRequest<{ account_id: string }>('/api/identity/v1/accounts/me', {
    method: 'POST',
  })
}

export async function loadLearners(accountId: string): Promise<LearnerProfile[]> {
  const learners = await apiRequest<Learner[]>('/api/identity/v1/learners')

  return Promise.all(learners.map(async (learner) => {
    const access = await apiRequest<LearnerAccess[]>(
      `/api/identity/v1/learners/${learner.learner_id}/access`,
    )

    const roles = access
      .filter((grant) =>
        grant.account_id === accountId &&
        grant.learner_id === learner.learner_id &&
        grant.status === 'active',
      )
      .map((grant) => grant.role)

    return { ...learner, access_roles: roles }
  }))
}

export interface LearningContext {
  context_id: string
  learner_id: string
  school_class_id?: string | null
  display_name: string
  context_type: string
  provider_name: string | null
  description: string | null
  status: 'active' | 'archived'
}

export interface UnitMilestone {
  unit_id: string
  target_date: string
}

export interface CurriculumAssociation {
  curriculum_association_id: string
  curriculum_id: string
  learning_context_id: string
  status: string
  unit_milestones?: UnitMilestone[]
  start_date?: string | null
  end_date?: string | null
}

export interface LearningObjective {
  objective_id: string
  title: string
  description: string
  success_criteria: string[]
}

export interface CurriculumTopic {
  topic_id: string
  title: string
  objectives: LearningObjective[]
}

export interface CurriculumUnit {
  unit_id: string
  title: string
  topics: CurriculumTopic[]
}

export interface PublishedCurriculum {
  curriculum: {
    curriculum_id: string
    title: string
    subject: string
    grade_level: string | null
    draft_revision: number
  }
  structure: {
    units: CurriculumUnit[]
  }
}

export interface CurriculumEntry {
  association: CurriculumAssociation
  published: PublishedCurriculum | null
  error: string | null
}

export function loadContexts(learnerId: string) {
  return apiRequest<LearningContext[]>(
    `/api/identity/v1/learners/${learnerId}/contexts`,
  )
}

export async function loadAssociatedCurricula(
  learnerId: string,
  contextId: string,
  scope?: ClassAssignmentScope,
): Promise<CurriculumEntry[]> {
  const path =
    `/api/curriculum/v1/learners/${learnerId}/contexts/` +
    `${contextId}/curriculum-associations`

  const query = scope ? schoolScopeQuery(scope) : ''
  const associations = await apiRequest<CurriculumAssociation[]>(path + query)

  return Promise.all(
    associations.map(async (association) => {
      try {
        const response = await apiRequest<{
          published: PublishedCurriculum
        }>(
          `${path}/${association.curriculum_association_id}/published${query}`,
        )

        return {
          association,
          published: response.published,
          error: null,
        }
      } catch (error) {
        return {
          association,
          published: null,
          error: error instanceof Error ? error.message : 'Unavailable',
        }
      }
    }),
  )
}

export interface LearnerSkillProgress {
  total_evidence_count: number
  correct_evidence_count: number
  independent_evidence_count: number
  independent_correct_count: number
  eligible_opportunity_count: number
  current_correct_streak: number
  criterion_attained_at: string | null
  revision: number
}

export interface LearnerCanonicalSkillState extends LearnerSkillProgress {
  learner_id: string
  skill_id: string
  skill_code: string
  criterion_attained_opportunity: number | null
  last_evidence_at: string | null
}

export function loadLearnerSkills(learnerId: string) {
  return apiRequest<LearnerCanonicalSkillState[]>(`/api/learner/v1/learners/${learnerId}/skills`)
}

export interface MappedSkillProgress {
  mapping_id: string
  skill_id: string
  skill_code: string
  state: LearnerSkillProgress | null
}

export interface ObjectiveProgress {
  objective_id: string
  resolution_status: string
  coverage_status: 'direct' | 'partial' | 'mixed' | 'unavailable'
  direct_skill_progress: MappedSkillProgress[]
  partial_skill_progress: MappedSkillProgress[]
}

export interface CurriculumProgress {
  learner_id: string
  context_id: string
  curriculum_association_id: string
  curriculum_id: string
  curriculum_revision: number
  objectives: ObjectiveProgress[]
}

export function loadCurriculumProgress(
  learnerId: string,
  contextId: string,
  associationId: string,
) {
  const query = new URLSearchParams({
    context_id: contextId,
  })

  return apiRequest<CurriculumProgress>(
    `/api/learner/v1/learners/${learnerId}/curriculum-associations/${associationId}/progress?${query}`,
  )
}

export function loadSchoolCurriculumProgress(
  scope: ClassAssignmentScope,
  learnerId: string,
  contextId: string,
  associationId: string,
) {
  const query = new URLSearchParams({
    context_id: contextId, school_id: scope.schoolId, class_id: scope.classId, role: scope.role,
  })
  return apiRequest<CurriculumProgress>(
    `/api/learner/v1/learners/${learnerId}/curriculum-associations/${associationId}/school-progress?${query}`,
  )
}

export interface LearningPacePrediction {
  skill_code: string
  state_revision: number | null
  status: 'available' | 'not_applicable' | 'unavailable'
  reason: string | null
  model_version: string | null
  probabilities: {
    within_3: number
    within_5: number
  } | null
}

export function loadLearningPace(
  learnerId: string,
  skillCode: string,
) {
  return apiRequest<LearningPacePrediction>(
    `/api/learner/v1/learners/${learnerId}/skills/${skillCode}/prediction`,
  )
}

export type SchoolRole = 'teacher' | 'administrator'

export interface StaffPersona {
  role: SchoolRole
  school_id: string
  school_name: string
}

export type AccountPersona = StaffPersona | {
  role: LearnerRole
  school_id: null
  school_name: null
}

export interface SchoolClass {
  class_id: string
  school_id: string
  display_name: string
  is_active: boolean
}

export interface SchoolStaff {
  membership_id: string
  account_id: string
  role: SchoolRole
}

export interface ClassLearner {
  learner_id: string
  display_name: string
}

export function loadPersonas() {
  return apiRequest<AccountPersona[]>('/api/identity/v1/accounts/me/personas')
}

export function loadSchoolClasses(schoolId: string, role: SchoolRole) {
  return apiRequest<SchoolClass[]>(
    `/api/identity/v1/schools/${schoolId}/classes?role=${role}`,
  )
}

export function loadSchoolStaff(schoolId: string) {
  return apiRequest<SchoolStaff[]>(`/api/identity/v1/schools/${schoolId}/staff`)
}

export function loadClassRoster(schoolId: string, classId: string, role: SchoolRole) {
  return apiRequest<ClassLearner[]>(
    `/api/identity/v1/schools/${schoolId}/classes/${classId}/learners?role=${role}`,
  )
}

export function createSchoolClass(schoolId: string, displayName: string) {
  return apiRequest<SchoolClass>(`/api/identity/v1/schools/${schoolId}/classes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ display_name: displayName }),
  })
}

export function assignClassTeacher(schoolId: string, classId: string, membershipId: string) {
  return apiRequest<void>(
    `/api/identity/v1/schools/${schoolId}/classes/${classId}/teachers/${membershipId}`,
    { method: 'PUT' },
    'no-content',
  )
}


export interface SchoolLearnerCreate {
  display_name: string
  student_account_id: string
  parent_account_id: string | null
  timezone: string
  preferred_language: string
}

export function loadSchoolLearners(schoolId: string) {
  return apiRequest<ClassLearner[]>(`/api/identity/v1/schools/${schoolId}/learners`)
}

export function createEnrolledLearner(schoolId: string, classId: string, request: SchoolLearnerCreate) {
  return apiRequest<ClassLearner>(`/api/identity/v1/schools/${schoolId}/classes/${classId}/learners`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
}

export function enrollSchoolLearner(schoolId: string, classId: string, learnerId: string) {
  return apiRequest<void>(
    `/api/identity/v1/schools/${schoolId}/classes/${classId}/learners/${learnerId}`,
    { method: 'PUT' },
    'no-content',
  )
}

export function removeClassEnrollment(schoolId: string, classId: string, learnerId: string) {
  return apiRequest<void>(
    `/api/identity/v1/schools/${schoolId}/classes/${classId}/learners/${learnerId}`,
    { method: 'DELETE' },
    'no-content',
  )
}

export function grantSchoolTeacher(schoolId: string, accountId: string) {
  return apiRequest<SchoolStaff>(
    `/api/identity/v1/schools/${schoolId}/staff/teachers/${encodeURIComponent(accountId)}`,
    { method: 'PUT' },
  )
}

export function revokeSchoolTeacher(schoolId: string, accountId: string) {
  return apiRequest<void>(
    `/api/identity/v1/schools/${schoolId}/staff/teachers/${encodeURIComponent(accountId)}`,
    { method: 'DELETE' },
    'no-content',
  )
}

export interface ClassAssignmentScope {
  schoolId: string
  classId: string
  role: SchoolRole
}

function schoolScopeQuery(scope: ClassAssignmentScope) {
  return '?' + new URLSearchParams({
    school_id: scope.schoolId, class_id: scope.classId, role: scope.role,
  })
}

function schoolContextPath(scope: ClassAssignmentScope, learnerId: string) {
  return `/api/identity/v1/schools/${scope.schoolId}/classes/${scope.classId}` +
    `/learners/${learnerId}/learning-context?role=${scope.role}`
}

export function loadSchoolContext(scope: ClassAssignmentScope, learnerId: string) {
  return apiRequest<LearningContext | null>(schoolContextPath(scope, learnerId))
}

export async function assignClassCurriculum(
  scope: ClassAssignmentScope,
  learnerId: string,
  curriculumId: string,
  startDate: string,
  endDate: string,
  unitMilestones: UnitMilestone[] = [],
) {
  const context = await apiRequest<LearningContext>(schoolContextPath(scope, learnerId), {
    method: 'PUT',
  })
  const path = `/api/curriculum/v1/learners/${learnerId}/contexts/${context.context_id}` +
    '/curriculum-associations' + schoolScopeQuery(scope)
  return apiRequest<CurriculumAssociation>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      curriculum_id: curriculumId,
      start_date: startDate || null,
      end_date: endDate || null,
      unit_milestones: unitMilestones,
    }),
  })
}

export function loadPublishedCurriculum(curriculumId: string) {
  return apiRequest<PublishedCurriculum>(
    `/api/curriculum/v1/curricula/${curriculumId}/published`,
  )
}

export function saveUnitMilestones(
  scope: ClassAssignmentScope,
  learnerId: string,
  association: CurriculumAssociation,
  milestones: UnitMilestone[],
) {
  const path = `/api/curriculum/v1/learners/${learnerId}/contexts/${association.learning_context_id}` +
    `/curriculum-associations/${association.curriculum_association_id}/milestones` +
    schoolScopeQuery(scope)
  return apiRequest<CurriculumAssociation>(path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ unit_milestones: milestones }),
  })
}

export interface ParentAccess {
  learner_access_id: string
  account_id: string
  learner_id: string
  role: 'parent'
  status: 'active' | 'revoked'
}

function parentAccessPath(schoolId: string, learnerId: string) {
  return `/api/identity/v1/schools/${encodeURIComponent(schoolId)}/learners/${encodeURIComponent(learnerId)}/parents`
}

export function loadSchoolParentAccess(schoolId: string, learnerId: string) {
  return apiRequest<ParentAccess[]>(parentAccessPath(schoolId, learnerId))
}

export function linkSchoolParent(schoolId: string, learnerId: string, parentAccountId: string) {
  return apiRequest<ParentAccess>(
    `${parentAccessPath(schoolId, learnerId)}/${encodeURIComponent(parentAccountId)}`,
    { method: 'PUT' },
  )
}

export function revokeSchoolParent(schoolId: string, learnerId: string, parentAccountId: string) {
  return apiRequest<void>(
    `${parentAccessPath(schoolId, learnerId)}/${encodeURIComponent(parentAccountId)}`,
    { method: 'DELETE' },
    'no-content',
  )
}
