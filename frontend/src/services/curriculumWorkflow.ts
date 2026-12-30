import type { CurriculumWorkbenchData, ObjectiveMapping, ProcessingJob } from './curriculum'

export type AuthoringStep = 'sources' | 'outline' | 'dependencies' | 'alignment' | 'publish'

export const AUTHORING_STEPS: { id: AuthoringStep; label: string }[] = [
  { id: 'sources', label: 'Source documents' },
  { id: 'outline', label: 'Structure' },
  { id: 'dependencies', label: 'Prerequisites' },
  { id: 'alignment', label: 'Skill alignment' },
  { id: 'publish', label: 'Publication' },
]

export function authoringStep(value?: string): AuthoringStep | null {
  return AUTHORING_STEPS.find((step) => step.id === value)?.id ?? null
}

export function issueStep(code: string): AuthoringStep {
  if (code === 'INCOMPLETE_STRUCTURE') return 'outline'
  if (code === 'INVALID_PREREQUISITE_GRAPH') return 'dependencies'
  if (['UNRESOLVED_OBJECTIVES', 'UNREVIEWED_OBJECTIVES', 'UNREVIEWED_SKILL_MAPPINGS',
    'INCONSISTENT_MAPPING_RESOLUTION', 'INACTIVE_CANONICAL_SKILLS'].includes(code)) return 'alignment'
  return 'publish'
}

// Mirrors the display-relevant review constraints without weakening the server's
// authoritative publication readiness or marking AI proposals as human reviews.
export function objectiveReviewComplete(objective: ObjectiveMapping): boolean {
  if (!objective.reviewed_at || !objective.resolution_rationale?.trim() ||
      !['mapped', 'unsupported'].includes(objective.resolution_status)) return false
  if (objective.mappings.some((mapping) => mapping.review_status === 'proposed' ||
    (mapping.review_status === 'approved' && mapping.skill_status !== 'active'))) return false
  const aligned = objective.mappings.some((mapping) => mapping.review_status === 'approved' &&
    (mapping.alignment_type === 'direct' || mapping.alignment_type === 'partial'))
  return (objective.resolution_status === 'mapped') === aligned
}

function running(job: ProcessingJob | null): boolean {
  return job?.status === 'pending' || job?.status === 'running'
}

export function curriculumWorkflow(data: CurriculumWorkbenchData) {
  const { curriculum, sources, structure, prerequisites, mappings, readiness, jobs } = data
  const revision = curriculum.draft_revision
  const consistent = [structure, prerequisites, mappings, readiness].every((part) => part.draft_revision === revision)
  const objectives = structure.units.flatMap((unit) => unit.topics.flatMap((topic) => topic.objectives))
  const savedIds = objectives.flatMap((objective) => objective.objective_id ? [objective.objective_id] : [])
  const incompleteStructure = !structure.units.length || !objectives.length || structure.units.some((unit) =>
    !unit.topics.length || unit.topics.some((topic) => !topic.objectives.length)) ||
    readiness.issues.some((issue) => issue.code === 'INCOMPLETE_STRUCTURE')
  const allExtracted = sources.length > 0 && sources.every(({ source }) => source.extraction_status === 'extracted')
  const extractedCount = sources.filter(({ source }) => source.extraction_status === 'extracted').length
  const invalidGraph = readiness.issues.some((issue) => issue.code === 'INVALID_PREREQUISITE_GRAPH')
  const alignmentIssues = readiness.issues.filter((issue) => issueStep(issue.code) === 'alignment')
  const invalidObjectives = new Set(alignmentIssues.flatMap((issue) => issue.objective_ids))
  const reviewedCount = [...new Set(savedIds)].filter((id) => {
    const matches = mappings.objectives.filter((objective) => objective.objective_id === id)
    return matches.length === 1 && !invalidObjectives.has(id) && objectiveReviewComplete(matches[0])
  }).length
  const hasMappingWork = Boolean(jobs['skill-mappings'] || mappings.objectives.some((objective) =>
    objective.ai_suggestion || objective.mappings.length || objective.resolution_status !== 'pending' || objective.reviewed_at))
  const sourceBusy = sources.some(({ job }) => running(job))
  const processing = sourceBusy || Object.values(jobs).some(running)
  const reviewComplete = objectives.length > 0 && savedIds.length === objectives.length &&
    reviewedCount === objectives.length && alignmentIssues.length === 0
  const editable = curriculum.status === 'draft'
  const canSubmit = editable && consistent && !processing && readiness.ready
  const canPublish = curriculum.status === 'in_review' && consistent && !processing && readiness.ready

  let recommended: AuthoringStep = 'publish'
  if (editable) {
    if (sourceBusy) recommended = 'sources'
    else if (running(jobs.structure)) recommended = 'outline'
    else if (running(jobs.prerequisites)) recommended = 'dependencies'
    else if (running(jobs['skill-mappings'])) recommended = 'alignment'
    else if (canSubmit) recommended = 'publish'
    else if (incompleteStructure) recommended = structure.units.length || allExtracted ? 'outline' : 'sources'
    else if (invalidGraph) recommended = 'dependencies'
    else if (hasMappingWork || prerequisites.prerequisites.length || jobs.prerequisites?.status === 'succeeded') recommended = 'alignment'
    else recommended = 'dependencies'
  }

  const descriptions: Record<AuthoringStep, string> = {
    sources: sourceBusy ? 'Extracting text' : sources.some(({ source }) => source.extraction_status === 'failed') ? 'Extraction failed' : sources.length ? `${extractedCount} of ${sources.length} extracted` : incompleteStructure ? 'No documents' : 'No source document',
    outline: running(jobs.structure) ? 'Generating' : jobs.structure?.status === 'failed' && incompleteStructure ? 'Generation failed' : incompleteStructure ? 'Needs structure' : `${objectives.length} objectives`,
    dependencies: running(jobs.prerequisites) ? 'Generating' : invalidGraph ? 'Needs attention' : prerequisites.prerequisites.length
      ? `${prerequisites.prerequisites.length} relationships` : jobs.prerequisites?.status === 'succeeded' ? 'None proposed' : jobs.prerequisites?.status === 'failed' ? 'Generation failed' : 'Optional',
    alignment: running(jobs['skill-mappings']) ? 'Generating' : jobs['skill-mappings']?.status === 'failed' && !reviewComplete ? 'Generation failed' : `${reviewedCount} of ${objectives.length} reviewed`,
    publish: curriculum.status === 'approved' ? 'Published' : curriculum.status === 'archived' ? 'Archived' :
      canPublish ? 'Ready to publish' : canSubmit ? 'Ready for review' : curriculum.status === 'in_review' ? 'In review' : 'Not ready',
  }
  return {
    consistent, processing, recommended, incompleteStructure, allExtracted, extractedCount,
    invalidGraph, reviewedCount, objectiveCount: objectives.length, reviewComplete,
    hasMappingWork, canSubmit, canPublish,
    steps: AUTHORING_STEPS.map((step) => ({ ...step, description: consistent ? descriptions[step.id] : 'Refreshing…' })),
  }
}

type UploadedSource = {
  source: import('./curriculum').CurriculumSource
  draft_revision: number
}

// Upload is a durable mutation even if queueing fails. Return those outcomes
// separately so the UI never asks the educator to upload a duplicate file.
export async function uploadAndQueueExtraction(
  upload: () => Promise<UploadedSource>,
  queue: (sourceId: string, revision: number) => Promise<unknown>,
) {
  const uploaded = await upload()
  if (!['pending', 'failed'].includes(uploaded.source.extraction_status)) {
    return { uploaded, status: 'already_prepared' as const }
  }
  try {
    await queue(uploaded.source.source_id, uploaded.draft_revision)
    return { uploaded, status: 'queued' as const }
  } catch (error: unknown) {
    return { uploaded, status: 'queue_failed' as const, error }
  }
}
