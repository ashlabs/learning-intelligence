import type { AssignedCheck } from './assessment'

export interface PairedResults {
  count: number
  baselineCorrect: number
  followupCorrect: number
  improved: number
  declined: number
}

function emptyResults(): PairedResults {
  return { count: 0, baselineCorrect: 0, followupCorrect: 0, improved: 0, declined: 0 }
}

export function compareClosedChecks(baseline: AssignedCheck, followup: AssignedCheck) {
  if (
    !baseline.closed_at || !followup.closed_at ||
    baseline.check_id === followup.check_id ||
    baseline.curriculum_revision !== followup.curriculum_revision
  ) return null

  const start = Date.parse(baseline.assigned_at)
  const end = Date.parse(baseline.closed_at)
  const nextStart = Date.parse(followup.assigned_at)
  const nextEnd = Date.parse(followup.closed_at)
  if (![start, end, nextStart, nextEnd].every(Number.isFinite) ||
    start > end || end > nextStart || nextStart > nextEnd) return null

  // The caller supplies two checks from the same authorized learner,
  // context and association; never join results across learners or classes.
  const key = (target: AssignedCheck['targets'][number]) =>
    JSON.stringify([target.objective_id, target.skill_id, target.alignment])
  const first = new Map(baseline.targets.map((target) => [key(target), target]))
  const second = new Map(followup.targets.map((target) => [key(target), target]))
  if (first.size !== baseline.targets.length || second.size !== followup.targets.length) return null

  const direct = emptyResults()
  const related = emptyResults()
  for (const [targetKey, before] of first) {
    const after = second.get(targetKey)
    if (!after || before.skill_code !== after.skill_code ||
      before.evidence_pending || after.evidence_pending ||
      before.outcome === 'unassessed' || after.outcome === 'unassessed') continue

    const group = before.alignment === 'direct' ? direct : related
    const wasCorrect = before.outcome === 'correct'
    const isCorrect = after.outcome === 'correct'
    group.count += 1
    group.baselineCorrect += Number(wasCorrect)
    group.followupCorrect += Number(isCorrect)
    group.improved += Number(!wasCorrect && isCorrect)
    group.declined += Number(wasCorrect && !isCorrect)
  }
  return {
    direct, related,
    matched: direct.count + related.count,
    baselineTargets: baseline.targets.length,
    followupTargets: followup.targets.length,
  }
}

export function comparableCheckPairs(checks: AssignedCheck[]) {
  const closed = checks.filter((check) => check.closed_at).sort((a, b) =>
    Date.parse(b.assigned_at) - Date.parse(a.assigned_at),
  )
  return closed.flatMap((followup, index) =>
    closed.slice(index + 1).flatMap((baseline) => {
      const results = compareClosedChecks(baseline, followup)
      return results ? [{
        key: `${baseline.check_id}:${followup.check_id}`, baseline, followup, results,
      }] : []
    }),
  )
}
