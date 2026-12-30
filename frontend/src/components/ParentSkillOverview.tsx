import { useEffect, useState } from 'react'
import { loadAssociatedCurricula } from '../services/api'
import type { LearningContext } from '../services/api'
import type { CurriculumSkillScope } from '../services/sharedSkillProfile'
import { SharedSkillProfile } from './SharedSkillProfile'

type Coverage = {
  scopes: CurriculumSkillScope[]
  unavailable: string[]
}

export function ParentSkillOverview({ learnerId, contexts }: {
  learnerId: string
  contexts: LearningContext[]
}) {
  const [coverage, setCoverage] = useState<Coverage | null>(null)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let cancelled = false

    async function load() {
      const result: Coverage = { scopes: [], unavailable: [] }
      // The API independently authorizes every learner/context/association.
      // Request only active contexts belonging to the selected learner.
      for (const context of contexts.filter((item) => item.status === 'active')) {
        if (context.learner_id !== learnerId) {
          result.unavailable.push('Learning context unavailable')
          continue
        }

        try {
          const entries = await loadAssociatedCurricula(learnerId, context.context_id)
          for (const { association, published } of entries) {
            if (association.status !== 'active') continue
            if (
              !published ||
              association.learning_context_id !== context.context_id ||
              association.curriculum_id !== published.curriculum.curriculum_id
            ) {
              result.unavailable.push(context.display_name)
              continue
            }
            result.scopes.push({
              associationId: association.curriculum_association_id,
              contextId: context.context_id,
              contextName: context.display_name,
              curriculumId: published.curriculum.curriculum_id,
              revision: published.curriculum.draft_revision,
              title: published.curriculum.title,
            })
          }
        } catch {
          result.unavailable.push(context.display_name)
        }
        if (cancelled) return
      }
      if (!cancelled) setCoverage(result)
    }

    void load()
    return () => { cancelled = true }
  }, [learnerId, contexts, refresh])

  if (!coverage) return <p role="status">Loading curriculum coverage…</p>

  return (
    <>
      {coverage.unavailable.length > 0 && (
        <p role="status">
          Some curriculum coverage is unavailable.{' '}
          <button className="text-button" onClick={() => {
            setCoverage(null)
            setRefresh((value) => value + 1)
          }}>Retry coverage</button>
        </p>
      )}
      <SharedSkillProfile
        learnerId={learnerId}
        scopes={coverage.scopes}
        coverageIncomplete={coverage.unavailable.length > 0}
        viewer="parent"
      />
    </>
  )
}
