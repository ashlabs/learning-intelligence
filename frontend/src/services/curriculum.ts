import { apiRequest } from './api'

const ROOT = '/api/curriculum/v1/curricula'

export type CurriculumStatus = 'draft' | 'in_review' | 'approved' | 'archived'

export interface CurriculumRecord {
  curriculum_id: string
  title: string
  description: string | null
  subject: string
  grade_level: string | null
  provider_name: string | null
  language: string
  status: CurriculumStatus
  draft_revision: number
  approved_at: string | null
}

export interface CurriculumMetadata {
  title: string
  description: string | null
  subject: string
  grade_level: string | null
  provider_name: string | null
  language: string
}

export interface CurriculumSource {
  source_id: string
  original_filename: string
  media_type: string
  file_size_bytes: number
  extraction_status: 'pending' | 'processing' | 'extracted' | 'failed'
  extraction_error: string | null
}

export interface SourceReference {
  source_id: string
  segment_id: string
  reference_type: string | null
  page_number: number | null
  start_line: number | null
  end_line: number | null
  heading_path: string[] | null
  derivation: 'explicit' | 'inferred' | 'manual'
}

interface StructureElement {
  title: string
  description: string | null
  source_references: SourceReference[]
}

export interface AuthoringObjective extends StructureElement {
  objective_id: string | null
  description: string
  success_criteria: string[]
}

export interface AuthoringTopic extends StructureElement {
  topic_id: string | null
  objectives: AuthoringObjective[]
}

export interface AuthoringUnit extends StructureElement {
  unit_id: string | null
  topics: AuthoringTopic[]
}

export interface CurriculumStructure {
  curriculum_id: string
  draft_revision: number
  units: AuthoringUnit[]
}

export interface Prerequisite {
  prerequisite_id: string
  objective_id: string
  prerequisite_objective_id: string
  dependency_type: 'required' | 'recommended'
  rationale: string
  source_references: SourceReference[]
  provenance_type: string
}

export interface PrerequisiteGraph {
  curriculum_id: string
  draft_revision: number
  prerequisites: Prerequisite[]
}

export interface SkillMapping {
  mapping_id: string
  skill_id: string
  skill_code: string
  skill_name: string
  skill_status: string
  alignment_type: 'direct' | 'partial' | 'supporting'
  rationale: string
  review_status: 'proposed' | 'approved' | 'rejected'
}

export interface ObjectiveMapping {
  objective_id: string
  title: string
  resolution_status: 'pending' | 'mapped' | 'unsupported' | 'ambiguous'
  resolution_rationale: string | null
  reviewed_at: string | null
  mappings: SkillMapping[]
}

export interface CurriculumSkillMappings {
  curriculum_id: string
  draft_revision: number
  objectives: ObjectiveMapping[]
}

export interface CurriculumReadiness {
  draft_revision: number
  ready: boolean
  issues: { code: string; message: string; objective_ids: string[] }[]
}

export type GenerationStage = 'structure' | 'prerequisites' | 'skill-mappings'

export interface ProcessingJob {
  job_id: string
  operation_type: string
  status: 'pending' | 'running' | 'succeeded' | 'failed'
  input_revision: number
  error_code: string | null
  error_message: string | null
}

export interface SourceWithJob {
  source: CurriculumSource
  job: ProcessingJob | null
}

export interface CurriculumWorkbenchData {
  curriculum: CurriculumRecord
  sources: SourceWithJob[]
  structure: CurriculumStructure
  prerequisites: PrerequisiteGraph
  mappings: CurriculumSkillMappings
  readiness: CurriculumReadiness
  jobs: Record<GenerationStage, ProcessingJob | null>
}

export function activeJob(job: ProcessingJob | null) {
  return job?.status === 'pending' || job?.status === 'running'
}

export function hasActiveJob(data: CurriculumWorkbenchData) {
  return data.sources.some((entry) => activeJob(entry.job)) ||
    Object.values(data.jobs).some(activeJob)
}

export function consistentRevision(data: CurriculumWorkbenchData) {
  const revision = data.curriculum.draft_revision
  return [data.structure, data.prerequisites, data.mappings, data.readiness]
    .every((part) => part.draft_revision === revision)
}

export function loadCurricula(offset = 0, status?: CurriculumStatus) {
  const query = new URLSearchParams({ limit: '20', offset: String(offset) })
  if (status) query.set('status', status)
  return apiRequest<{ items: CurriculumRecord[]; total: number; limit: number; offset: number }>(
    `${ROOT}?${query}`,
  )
}

export function createCurriculum(metadata: CurriculumMetadata) {
  return apiRequest<CurriculumRecord>(ROOT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(metadata),
  })
}

export function updateCurriculum(id: string, revision: number, metadata: CurriculumMetadata) {
  return apiRequest<CurriculumRecord>(`${ROOT}/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...metadata, expected_revision: revision }),
  })
}

export function uploadCurriculumSource(id: string, revision: number, file: File) {
  const body = new FormData()
  body.append('file', file)
  body.append('expected_revision', String(revision))
  return apiRequest<{ source: CurriculumSource; draft_revision: number }>(
    `${ROOT}/${id}/sources`,
    { method: 'POST', body },
  )
}

export function extractCurriculumSource(id: string, sourceId: string, revision: number) {
  return apiRequest<ProcessingJob>(`${ROOT}/${id}/sources/${sourceId}/extract`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: revision }),
  })
}

export function loadExtractedText(id: string, sourceId: string) {
  return apiRequest<{ extracted_text: string; extraction_segments: unknown[] }>(
    `${ROOT}/${id}/sources/${sourceId}/extracted-text`,
  )
}

const generationStatus: Record<GenerationStage, string> = {
  structure: 'generation-status',
  prerequisites: 'prerequisite-generation-status',
  'skill-mappings': 'skill-mapping-generation-status',
}

export function generateCurriculumStage(
  id: string, revision: number, stage: GenerationStage, overwriteExisting: boolean,
) {
  return apiRequest<ProcessingJob>(`${ROOT}/${id}/generate-${stage}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: revision, overwrite_existing: overwriteExisting }),
  })
}

export async function loadCurriculumWorkbench(id: string): Promise<CurriculumWorkbenchData> {
  const path = `${ROOT}/${id}`
  const [sources, structure, prerequisites, mappings, readiness, structureJob, prerequisiteJob, mappingJob] =
    await Promise.all([
      apiRequest<CurriculumSource[]>(`${path}/sources`),
      apiRequest<CurriculumStructure>(`${path}/structure`),
      apiRequest<PrerequisiteGraph>(`${path}/prerequisites`),
      apiRequest<CurriculumSkillMappings>(`${path}/skill-mappings`),
      apiRequest<CurriculumReadiness>(`${path}/readiness`),
      apiRequest<ProcessingJob | null>(`${path}/${generationStatus.structure}`),
      apiRequest<ProcessingJob | null>(`${path}/${generationStatus.prerequisites}`),
      apiRequest<ProcessingJob | null>(`${path}/${generationStatus['skill-mappings']}`),
    ])
  const sourcesWithJobs = await Promise.all(sources.map(async (source) => {
    const jobs = await apiRequest<ProcessingJob[]>(`${path}/sources/${source.source_id}/jobs`)
    return { source, job: jobs[0] ?? null }
  }))
  const curriculum = await apiRequest<CurriculumRecord>(path)
  return {
    curriculum,
    sources: sourcesWithJobs,
    structure,
    prerequisites,
    mappings,
    readiness,
    jobs: {
      structure: structureJob,
      prerequisites: prerequisiteJob,
      'skill-mappings': mappingJob,
    },
  }
}
