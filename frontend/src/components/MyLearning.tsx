import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { loadAssociatedCurricula, loadContexts } from '../services/api'
import type {
  CurriculumEntry,
  CurriculumProgress,
  LearnerProfile,
  LearningContext,
} from '../services/api'
import { keycloak } from '../services/auth'
import { CurriculumUnits } from './CurriculumUnits'
import { SharedSkillProfile } from './SharedSkillProfile'
import { LearnerHome } from './LearnerHome'
import { verifiedHomeProjection } from '../services/learnerHome'
import type { HomeActivity, HomeCurriculum } from '../services/learnerHome'
import type { CurriculumSkillScope, SharedSkillProfile as Profile } from '../services/sharedSkillProfile'
import { CurriculumNavigation } from './CurriculumNavigation'
import { useWorkspaceNavigation } from '../services/workspaceNavigation'
import { activitySearch, readActivity, routeSelection, selectionParts } from '../services/workspaceRoutes'
import type { ActivityRoute } from '../services/workspaceRoutes'
import type { PracticeWindow } from '../services/learningPlan'
import { buildCurriculumNavigation, findNavigationNode } from '../services/curriculumNavigation'
import type { NavigationSelection } from '../services/curriculumNavigation'

interface ContextCurricula {
  context: LearningContext
  entries: CurriculumEntry[]
  error: string | null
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

function StudentCurricula({ learnerId, navigationHost }: { learnerId: string; navigationHost?: HTMLElement | null }) {
  const [state, setState] = useState<DashboardState>({ status: 'loading' })
  const { parts, go, href, search, pathname, navigationType } = useWorkspaceNavigation()
  const associationId = parts[2] === 'curricula' ? parts[3] : undefined
  const selection = routeSelection(parts.slice(4))
  const activity = readActivity(search)
  const pendingWindow = useRef<{ url: string; window: PracticeWindow } | null>(null)
  const learnerPath = ['learners', learnerId]
  const curriculumPath = associationId ? [...learnerPath, 'curricula', associationId] : learnerPath
  const [projections, setProjections] = useState<Record<string, CurriculumProgress>>({})
  const focused = Boolean(activity)
  const [homeProfile, setHomeProfile] = useState<Profile | null>(null)
  const [homeIncomplete, setHomeIncomplete] = useState(false)
  const [progressLoaded, setProgressLoaded] = useState(false)
  const updateOverviewProgress = useCallback((results: CurriculumProgress[], summary: { profile: Profile; incomplete: boolean } | null) => {
    setHomeProfile(summary?.profile ?? null)
    setHomeIncomplete(summary?.incomplete ?? true)
    setProgressLoaded(true)
    setProjections(Object.fromEntries(results.map((result) => [result.curriculum_association_id, result])))
  }, [])
  const updateSelectedProgress = useCallback((associationId: string, progress: CurriculumProgress | null) => {
    setProjections((current) => {
      const next = { ...current }
      if (progress) next[associationId] = progress
      else delete next[associationId]
      return next
    })
  }, [])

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

  const groups = useMemo(() => state.status === 'ready' ? state.groups : [], [state])
  const curricula = useMemo<HomeCurriculum[]>(() => groups.flatMap(({ context, entries }) =>
    entries.flatMap(({ association, published }) => published &&
      context.learner_id === learnerId && association.learning_context_id === context.context_id &&
      association.curriculum_id === published.curriculum.curriculum_id
      ? [{ context, association, published }] : [])), [groups, learnerId])
  const skillScopes = useMemo<CurriculumSkillScope[]>(() => curricula.map(({ context, association, published }) => ({
    associationId: association.curriculum_association_id,
    contextId: context.context_id,
    contextName: context.display_name,
    curriculumId: published.curriculum.curriculum_id,
    revision: published.curriculum.draft_revision,
    title: published.curriculum.title,
  })), [curricula])
  const treeGroups = useMemo(() => curricula.map((curriculum) => {
    const { context, association, published } = curriculum
    const verified = verifiedHomeProjection(learnerId, curriculum, projections[association.curriculum_association_id])
    return {
      key: association.curriculum_association_id,
      context: `${context.display_name} · Revision ${published.curriculum.draft_revision}`,
      root: buildCurriculumNavigation(published, [verified], [association]),
    }
  }), [curricula, projections, learnerId])
  // Resolve the URL only against the loaded, authorized learner associations.
  const matches = curricula.filter((item) => item.association.curriculum_association_id === associationId)
  const selected = matches.length === 1 ? matches[0] : undefined
  const selectedTree = selected && treeGroups.find((group) => group.key === associationId)
  const selectedContent = selectedTree && selection ? findNavigationNode(selectedTree.root, selection) : undefined

  function openCurriculum(curriculum: HomeCurriculum, shortcut?: HomeActivity) {
    const next = [...learnerPath, 'curricula', curriculum.association.curriculum_association_id]
    if (shortcut?.kind === 'practice' || shortcut?.kind === 'study') {
      const target = shortcut.target
      go([...next, 'objectives', target.objectiveId], activitySearch(shortcut.kind === 'practice'
        ? { kind: 'practice', objectiveId: target.objectiveId, skillId: target.skillId, alignment: target.alignment }
        : { kind: 'study', objectiveId: target.objectiveId, skillId: target.skillId }))
    } else if (shortcut?.kind === 'assigned-check') go(next, activitySearch({ kind: 'assigned-check', checkId: shortcut.checkId }))
    else go(next, activitySearch(shortcut?.kind === 'history' ? { kind: 'history' } : null))
    document.getElementById('workspace-main')?.scrollIntoView({ block: 'start' })
  }

  function navigateActivity(next: ActivityRoute | null, window?: PracticeWindow, scope?: NavigationSelection) {
    const nextParts = [...curriculumPath, ...selectionParts(scope ?? selection)]
    const query = activitySearch(next)
    if (window) pendingWindow.current = { url: href(nextParts, query), window }
    else pendingWindow.current = null
    go(nextParts, query, !next)
  }

  const selectedNode = selected ? {
    groupKey: selected.association.curriculum_association_id,
    ...(selection ?? { kind: 'curriculum' as const, id: selected.published.curriculum.curriculum_id }),
  } : undefined

  const navigation = navigationHost && state.status === 'ready' ? createPortal(
    <CurriculumNavigation groups={treeGroups} selected={selectedNode} focused={focused}
      onSelect={({ groupKey, kind, id }) => {
        if (focused || !curricula.some((item) => item.association.curriculum_association_id === groupKey)) return
        go([...learnerPath, 'curricula', groupKey, ...selectionParts({ kind, id })])
        document.getElementById('workspace-main')?.scrollIntoView({ block: 'start' })
      }} />, navigationHost) : null

  if (state.status === 'ready' && associationId) {
    if (!selected || (selection && !selectedContent)) return <>
      {navigation}<p role="alert" className="error-message">This curriculum or content is not available in your current learning profile.</p>
      <button className="text-button" onClick={() => go(learnerPath)}>Return to My learning</button>
    </>
    const { context, association, published } = selected
    return <>
      {navigation}
      <section className="workspace-section">
        <button className="text-button" onClick={() => go(learnerPath)}>← My learning</button>
        <h2>{published.curriculum.title}</h2>
        <p>{context.display_name} · {published.curriculum.subject} · Revision {published.curriculum.draft_revision}</p>
        {selection && selectedContent && <div className="workspace-breadcrumbs">
          <button className="text-button" onClick={() => go(curriculumPath)}>Whole curriculum</button>
          <span aria-hidden="true"> / </span><span>{selectedContent.title}</span>
        </div>}
        <article className="curriculum-panel">
          <CurriculumUnits key={pathname + search}
            learnerId={learnerId} contextId={context.context_id} associationId={association.curriculum_association_id}
            published={published} unitMilestones={association.unit_milestones ?? []}
            navigationSelection={selection} activity={activity} autoStartPractice={navigationType === 'PUSH'}
            practiceWindow={pendingWindow.current?.url === pathname + search ? pendingWindow.current.window : undefined}
            onNavigateActivity={navigateActivity} onProgressChange={updateSelectedProgress} showHistory />
        </article>
      </section>
    </>
  }

  if (state.status === 'loading') return <p role="status">Loading your curricula…</p>
  if (state.status === 'error') return <p className="error-message" role="alert">{state.message}</p>

  const coverageIncomplete = curricula.length !== groups.reduce((sum, group) => sum + group.entries.filter((entry) => entry.published).length, 0) || state.groups.some(({ error, entries }) =>
    Boolean(error) || entries.some((entry) => !entry.published),
  )

  return (
    <>
      {navigation}
      <LearnerHome learnerId={learnerId} curricula={curricula} projections={projections}
        profile={homeProfile} progressLoaded={progressLoaded} incomplete={coverageIncomplete || homeIncomplete}
        onOpen={openCurriculum} />
      {state.groups.flatMap(({ context, entries, error }) => [
        ...(error ? [<p key={context.context_id} className="error-message" role="alert">{context.display_name}: {error}</p>] : []),
        ...entries.filter((entry) => !entry.published).map((entry) =>
          <p key={entry.association.curriculum_association_id} className="error-message" role="alert">
            {context.display_name}: Unable to load curriculum: {entry.error}
          </p>),
      ])}
      <details className="learner-shared-details">
        <summary>Shared skill profile</summary>
        <SharedSkillProfile learnerId={learnerId} scopes={skillScopes} coverageIncomplete={coverageIncomplete}
          onCurriculumProgress={updateOverviewProgress} embedded />
      </details>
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

export default function MyLearning({ learners, navigationHost }: { learners: LearnerProfile[]; navigationHost?: HTMLElement | null }) {
  const { parts, go } = useWorkspaceNavigation()
  const requested = parts[0] === 'learners' ? parts[1] : null
  const [preferred, setPreferred] = useState(rememberedProfile)
  const learner = requested ? learners.find((profile) => profile.learner_id === requested)
    : learners.length === 1 ? learners[0] : learners.find((profile) => profile.learner_id === preferred)
  useEffect(() => {
    if (!requested && learner) go(['learners', learner.learner_id], '', true)
  }, [requested, learner, go])

  function changeProfile(id: string) {
    if (!learners.some((profile) => profile.learner_id === id)) return

    setPreferred(id)
    go(['learners', id])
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
          <h1>My learning</h1>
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
        <StudentCurricula key={learner.learner_id} learnerId={learner.learner_id} navigationHost={navigationHost} />
      ) : (
        <><p className="empty-state">
          {requested ? 'This learning profile is not available to your account.' : learners.length ? 'Select your learning profile to continue.' : 'No active student profile is associated with this account.'}
        </p>{requested && <button className="text-button" onClick={() => go([])}>Return to My learning</button>}</>
      )}
    </section>
  )
}
