import type { PracticeHistoryEntry } from './assessment'
import type { OrchestrationResult } from './orchestration'

export function recentObjectiveAttempts(
  entries: PracticeHistoryEntry[],
  objectiveId: string,
  revision: number,
  limit = 5,
) {
  // The history endpoint supplies recent attempts in descending time order.
  return entries.filter((entry) =>
    entry.objective_id === objectiveId && entry.curriculum_revision === revision,
  ).slice(0, limit)
}

export function approvedStudyResources(resources: OrchestrationResult['resources']) {
  const seen = new Set<string>()
  return resources.filter((resource) => {
    try {
      const url = new URL(resource.url)
      if (url.protocol !== 'https:' || url.hostname !== 'openstax.org' ||
        url.username || url.password || url.port || seen.has(url.href)) return false
      seen.add(url.href)
      return true
    } catch {
      return false
    }
  })
}
