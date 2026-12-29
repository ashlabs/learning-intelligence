import { useEffect, useState } from 'react'
import { loadLearnerSkills } from '../services/api'
import { practiceWindowProgress } from '../services/learningPlan'
import type { PracticeWindow } from '../services/learningPlan'

export type PracticeWindowSnapshot = {
  learnerId: string
  window: PracticeWindow
  refresh: number
  progress: ReturnType<typeof practiceWindowProgress>
} | {
  learnerId: string
  window: PracticeWindow
  refresh: number
  error: string
}

export function usePracticeWindowProgress(
  learnerId: string,
  window: PracticeWindow | undefined,
  refresh: number,
) {
  const [snapshot, setSnapshot] = useState<PracticeWindowSnapshot | null>(null)

  useEffect(() => {
    if (!window) return
    let cancelled = false
    loadLearnerSkills(learnerId)
      .then((states) => {
        if (cancelled) return
        if (states.some((state) => state.learner_id !== learnerId)) {
          throw new Error('Learner skill scope mismatch.')
        }
        const state = states.find((candidate) => candidate.skill_id === window.target.skillId)
        if (state && state.skill_code !== window.target.skillCode) {
          throw new Error('Canonical skill identity mismatch.')
        }
        setSnapshot({ learnerId, window, refresh, progress: practiceWindowProgress(window, state ?? null) })
      })
      .catch(() => {
        if (!cancelled) setSnapshot({
          learnerId, window, refresh, error: 'Eligible practice progress is temporarily unavailable.',
        })
      })
    return () => { cancelled = true }
  }, [learnerId, window, refresh])

  // Treat a prior snapshot as stale immediately after a new verified response,
  // rather than allowing an extra question before the refreshed evidence arrives.
  return snapshot?.learnerId === learnerId && snapshot.window === window && snapshot.refresh === refresh
    ? snapshot : null
}
