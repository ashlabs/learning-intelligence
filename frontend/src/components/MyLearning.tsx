import { useEffect, useState } from 'react'
import { loadAssociatedCurricula, loadContexts } from '../services/api'
import type {
  CurriculumEntry,
  LearnerProfile,
  LearningContext,
  PublishedCurriculum,
  UnitMilestone,
} from '../services/api'
import { keycloak } from '../services/auth'
import { CurriculumUnits } from './CurriculumUnits'
import { SharedSkillProfile } from './SharedSkillProfile'
import type { CurriculumSkillScope } from '../services/sharedSkillProfile'

interface ContextCurricula {
  context: LearningContext
  entries: CurriculumEntry[]
  error: string | null
}

interface SelectedCurriculum {
  context: LearningContext
  associationId: string
  unitMilestones: UnitMilestone[]
  published: PublishedCurriculum
}

type DashboardState =
  | { status: 'loading' }
  | { status: 'ready'; groups: ContextCurricula[] }
  | { status: 'error'; message: string }

function messageFor(error: unknown): string {
  return error instanceof Error ? error.message : 'Unable to load curricula'
}

async function loadStudentCurricula(learnerId: string): Promise<ContextCurricula[]> {
  const contexts = await loadContexts(learnerId)

  return Promise.all(
    contexts.filter((context) => context.status === 'active').map(async (context) => {
      try {
        const entries = await loadAssociatedCurricula(learnerId, context.context_id)
        return {
          context,
          entries: entries.filter(({ association }) => association.status === 'active'),
          error: null,
        }
      } catch (error) {
        return { context, entries: [], error: messageFor(error) }
      }
    }),
  )
}

function StudentCurricula({ learnerId }: { learnerId: string }) {
  const [state, setState] = useState<DashboardState>({ status: 'loading' })
  const [selected, setSelected] = useState<SelectedCurriculum | null>(null)

  useEffect(() => {
    let cancelled = false

    loadStudentCurricula(learnerId)
      .then((groups) => {
        if (!cancelled) setState({ status: 'ready', groups })
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: 'error', message: messageFor(error) })
      })

    return () => {
      cancelled = true
    }
  }, [learnerId])

  if (selected) {
    return (
      <section className="workspace-section">
        <button className="text-button" onClick={() => setSelected(null)}>
          ← My curricula
        </button>
        <h2>{selected.published.curriculum.title}</h2>
        <p>
          {selected.context.display_name} · {selected.published.curriculum.subject}
          {' · Revision '}{selected.published.curriculum.draft_revision}
        </p>

        <article className="curriculum-panel">
          <CurriculumUnits
            key={selected.associationId}
            learnerId={learnerId}
            contextId={selected.context.context_id}
            associationId={selected.associationId}
            published={selected.published}
            unitMilestones={selected.unitMilestones}
            showHistory
          />
        </article>
      </section>
    )
  }

  if (state.status === 'loading') return <p role="status">Loading your curricula…</p>
  if (state.status === 'error') return <p className="error-message" role="alert">{state.message}</p>

  const skillScopes: CurriculumSkillScope[] = state.groups.flatMap(({ context, entries }) =>
    entries.flatMap(({ association, published }) => published ? [{
      associationId: association.curriculum_association_id,
      contextId: context.context_id,
      contextName: context.display_name,
      curriculumId: published.curriculum.curriculum_id,
      revision: published.curriculum.draft_revision,
      title: published.curriculum.title,
    }] : []),
  )
  const coverageIncomplete = state.groups.some(({ error, entries }) =>
    Boolean(error) || entries.some((entry) => !entry.published),
  )

  return (
    <>
      <SharedSkillProfile learnerId={learnerId} scopes={skillScopes} coverageIncomplete={coverageIncomplete} />
      {state.groups.length === 0 && (
        <p className="empty-state">No active learning contexts are configured for you.</p>
      )}
      {state.groups.map(({ context, entries, error }) => (
        <section className="workspace-section" key={context.context_id}>
          <h2>{context.display_name}</h2>

          {error ? (
            <p className="error-message" role="alert">{error}</p>
          ) : entries.length === 0 ? (
            <p>No active curricula are associated with this context.</p>
          ) : (
            <div className="my-curriculum-grid">
              {entries.map(({ association, published, error }) => (
                <article className="curriculum-panel my-curriculum-card" key={association.curriculum_association_id}>
                  {published ? (
                    <>
                      <h3>{published.curriculum.title}</h3>
                      <p>{published.curriculum.subject} · {published.structure.units.length} units</p>
                      {association.start_date && <p>Starts: {association.start_date}</p>}
                      {association.end_date && <p>Target completion: {association.end_date}</p>}
                      <button
                        className="secondary-button"
                        onClick={() => setSelected({
                          context,
                          associationId: association.curriculum_association_id,
                          unitMilestones: association.unit_milestones ?? [],
                          published,
                        })}
                      >
                        Open curriculum
                      </button>
                    </>
                  ) : (
                    <p className="error-message" role="alert">Unable to load curriculum: {error}</p>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      ))}
    </>
  )
}

function profilePreferenceKey(): string | null {
  const subject = keycloak.tokenParsed?.sub
  return subject ? `learning-intelligence:student-profile:${subject}` : null
}

function rememberedProfile(): string | null {
  try {
    const key = profilePreferenceKey()
    return key ? window.localStorage.getItem(key) : null
  } catch {
    return null
  }
}

export default function MyLearning({ learners }: { learners: LearnerProfile[] }) {
  const [profileId, setProfileId] = useState(rememberedProfile)
  const learner = learners.length === 1
    ? learners[0]
    : learners.find((profile) => profile.learner_id === profileId)

  function changeProfile(id: string) {
    if (!learners.some((profile) => profile.learner_id === id)) return

    setProfileId(id)
    try {
      const key = profilePreferenceKey()
      if (key) window.localStorage.setItem(key, id)
    } catch {
      // The selected profile remains available for the current session.
    }
  }

  return (
    <section>
      <div className="my-learning-heading">
        <div className="page-heading">
          <h1>My Learning</h1>
          {learner && <p>{learner.display_name}</p>}
        </div>

        {learners.length > 1 && (
          <label className="my-profile-switcher">
            Learning as
            <select value={learner?.learner_id ?? ''} onChange={(event) => changeProfile(event.target.value)}>
              <option value="" disabled>Select your profile</option>
              {learners.map((profile) => (
                <option key={profile.learner_id} value={profile.learner_id}>
                  {profile.display_name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {learner ? (
        <StudentCurricula key={learner.learner_id} learnerId={learner.learner_id} />
      ) : (
        <p className="empty-state">
          {learners.length ? 'Select your learning profile to continue.' : 'No active student profile is associated with this account.'}
        </p>
      )}
    </section>
  )
}
