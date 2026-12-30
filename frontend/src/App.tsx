import { useState } from 'react'
import { Link, Navigate} from 'react-router-dom'
import { authorizedPersona, personaPath } from './services/workspaceRoutes'
import { useWorkspaceNavigation } from './services/workspaceNavigation'
import type { AccountPersona, LearnerProfile } from './services/api'
import { signIn, signOut } from './services/auth'
import './App.css'
import './Workspace.css'
import LearnerBrowser from './components/LearnerBrowser'
import MyLearning from './components/MyLearning'
import QuestionBank from './components/QuestionBank'
import SchoolDashboard from './components/SchoolDashboard'
import CurriculumManager from './components/CurriculumManager'
import { DemoFeedback } from './components/DemoFeedback'

export type AppState =
  | { status: 'loading' }
  | { status: 'signed-out' }
  | { status: 'ready'; accountId: string; learners: LearnerProfile[]; personas: AccountPersona[] }
  | { status: 'error'; message: string }

function personaKey(persona: AccountPersona) {
  return `${persona.role}:${persona.school_id ?? 'personal'}`
}

function personaLabel(persona: AccountPersona) {
  const label = {
    student: 'Learner',
    parent: 'Parent',
    teacher: 'Teacher',
    administrator: 'Administrator',
  }[persona.role]

  return persona.school_name ? `${label} · ${persona.school_name}` : label
}

export default function App({ state }: { state: AppState }) {
  const [actionError, setActionError] = useState('')
  // const navigateTo = useNavigate()
  const { route, parts, go, href, pathname } = useWorkspaceNavigation()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia('(max-width: 760px)').matches)
  const [navigationHost, setNavigationHost] = useState<HTMLDivElement | null>(null)
  const learners = state.status === 'ready' ? state.learners : []
  const personas = state.status === 'ready' ? state.personas : []
  const students = learners.filter((learner) =>
    learner.status === 'active' && learner.access_roles.includes('student'),
  )
  const managed = learners.filter((learner) => learner.access_roles.includes('parent'))
  const preferred = personas.find((persona) => persona.role === 'student' && students.length > 0)
    ?? personas.find((persona) => persona.role === 'parent')
    ?? personas[0]
  const activePersona = route ? authorizedPersona(route, personas) : pathname === '/' ? preferred : undefined
  const showQuestions = parts[0] === 'questions'
  const canAuthorCurriculum = activePersona?.role === 'teacher' || activePersona?.role === 'administrator'
  const showCurricula = parts[0] === 'curricula' && canAuthorCurriculum
  const overview = !showQuestions && !showCurricula
  const overviewKey = activePersona ? personaKey(activePersona) : 'none'
  const overviewLabel = activePersona?.role === 'student' ? 'My Learning'
    : activePersona?.role === 'parent' ? 'Child overview'
      : activePersona?.role === 'teacher' ? 'Class overview' : 'School overview'

  const homeParts = (activePersona?.role === 'student' || activePersona?.role === 'parent') && parts[0] === 'learners' && parts[1]
    ? parts.slice(0, 2) : []
  function navigate(next: 'overview' | 'questions' | 'curricula') {
    go(next === 'overview' ? homeParts : [next])
    if (window.matchMedia('(max-width: 760px)').matches) setSidebarCollapsed(true)
  }

  async function authenticate(action: () => Promise<void>) {
    setActionError('')
    try {
      await action()
    } catch {
      setActionError('Unable to complete authentication. Please try again.')
    }
  }

  if (state.status === 'ready' && pathname === '/' && preferred) return <Navigate to={personaPath(preferred)} replace />
  const unavailableRoute = state.status === 'ready' && pathname !== '/' && (!route || !activePersona)

  return (
    <>
      <header className="site-header modern-header">
        <div className="brand-actions">
          {state.status === 'ready' && (
            <button className="sidebar-toggle" type="button" aria-label={sidebarCollapsed ? 'Show navigation' : 'Hide navigation'}
              aria-expanded={!sidebarCollapsed} aria-controls="workspace-sidebar" onClick={() => setSidebarCollapsed((value) => !value)}>
              <span aria-hidden="true" className="sidebar-toggle-icon">☰</span>
            </button>
          )}
          <Link className="wordmark" to={activePersona ? href(homeParts) : "/"}>
            <span className="brand-name">Learning <strong>Intelligence</strong></span>
          </Link>
        </div>
        {state.status === 'ready' && (
          <div className="account-actions modern-account-actions">
            {personas.length > 0 && (
              <label className="persona-switcher">
                <span className="visually-hidden">Switch persona</span>
                <select value={activePersona ? personaKey(activePersona) : ''} onChange={(event) => {
                  const next = personas.find((persona) => personaKey(persona) === event.target.value)
                  // if (next) navigateTo(personaPath(next))
                  if (next) window.location.assign(personaPath(next))
                }}>
                  {!activePersona && <option value="" disabled>Select workspace</option>}
                  {personas.map((persona) => <option key={personaKey(persona)} value={personaKey(persona)}>{personaLabel(persona)}</option>)}
                </select>
              </label>
            )}
            <details className="account-details">
              <summary>Account details</summary>
              <div className="account-card">
                <strong>Account ID</strong>
                <code>{state.accountId}</code>
                <p>Share this ID with your school administrator for onboarding.</p>
              </div>
            </details>
            <button className="secondary-button" onClick={() => void authenticate(signOut)}>Sign out</button>
          </div>
        )}
      </header>

      {state.status === 'ready' ? (
        <div className={`app-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
          <aside id="workspace-sidebar" className="workspace-sidebar" hidden={sidebarCollapsed}>
            <nav className="sidebar-main-nav" aria-label="Workspace navigation">
              <span className="sidebar-section-label">Workspace</span>
              {activePersona && <button type="button" aria-current={overview ? 'page' : undefined} onClick={() => navigate('overview')}>
                {overviewLabel}
              </button>}
              {canAuthorCurriculum && (
                <button type="button" aria-current={showCurricula ? 'page' : undefined} onClick={() => navigate('curricula')}>
                  Curriculum authoring
                </button>
              )}
              {activePersona && <button type="button" aria-current={showQuestions ? 'page' : undefined} onClick={() => navigate('questions')}>
                Question Bank
              </button>}
            </nav>
            <div className="sidebar-context" ref={setNavigationHost} />
          </aside>
          <main className="workspace shell-workspace" id="workspace-main">
            {unavailableRoute ? <section><h1>Page unavailable</h1><p>This page is not available within your authorized roles.</p>
              {preferred && <Link className="text-button" to={personaPath(preferred)}>Return to my workspace</Link>}</section>
              : showQuestions ? <QuestionBank key={overviewKey} /> : showCurricula ? <CurriculumManager key={overviewKey} /> : (
              activePersona?.role === 'student' ? <MyLearning key={overviewKey} learners={students} navigationHost={navigationHost} />
                : activePersona?.role === 'parent' ? <LearnerBrowser key={overviewKey} learners={managed} />
                  : activePersona?.role === 'teacher' || activePersona?.role === 'administrator'
                    ? <SchoolDashboard key={overviewKey} persona={activePersona} navigationHost={navigationHost} />
                    : <p className="empty-state">No learning or school role is assigned to this account.</p>
            )}
            {activePersona && !unavailableRoute && overview && (parts.length === 0 || (parts[0] === 'learners' && parts.length === 2)) && <DemoFeedback key={personaKey(activePersona)} perspective={activePersona.role} />}
            {actionError && <p className="error-message" role="alert">{actionError}</p>}
          </main>
        </div>
      ) : (
        <main className="workspace">
          {state.status === 'loading' && <p role="status">Checking your session...</p>}
          {state.status === 'signed-out' && (
            <section className="sign-in">
              <h1>Welcome to Learning Intelligence.</h1>
              <p>Access your curricula, personalized practice and learning progress.</p>
              <button className="primary-button" onClick={() => void authenticate(signIn)}>Sign in</button>
            </section>
          )}
          {state.status === 'error' && (
            <section role="alert">
              <h1>Unable to load your workspace</h1>
              <p>{state.message}</p>
              <button className="primary-button" onClick={() => window.location.reload()}>Retry</button>
            </section>
          )}
          {actionError && <p className="error-message" role="alert">{actionError}</p>}
        </main>
      )}
    </>
  )
}
