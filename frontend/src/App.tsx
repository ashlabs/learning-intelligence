import { useState } from 'react'
import type { AccountPersona, LearnerProfile } from './services/api'
import { signIn, signOut } from './services/auth'
import './App.css'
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
  const [workspace, setWorkspace] = useState<string | null>(null)
  const learners = state.status === 'ready' ? state.learners : []
  const personas = state.status === 'ready' ? state.personas : []
  const students = learners.filter((learner) =>
    learner.status === 'active' && learner.access_roles.includes('student'),
  )
  const managed = learners.filter((learner) => learner.access_roles.includes('parent'))
  const preferred = personas.find((persona) => persona.role === 'student' && students.length > 0)
    ?? personas.find((persona) => persona.role === 'parent')
    ?? personas[0]
  const activePersona = personas.find((persona) => personaKey(persona) === workspace) ?? preferred
  const showQuestions = workspace === 'questions'
  const canAuthorCurriculum = personas.some((persona) => persona.role === 'teacher' || persona.role === 'administrator')
  const showCurricula = workspace === 'curricula' && canAuthorCurriculum

  async function authenticate(action: () => Promise<void>) {
    setActionError('')

    try {
      await action()
    } catch {
      setActionError('Unable to complete authentication. Please try again.')
    }
  }

  return (
    <>
      <header className="site-header">
        <a className="wordmark" href="/">
          Learning<span> Intelligence</span>
        </a>

        {state.status === 'ready' && (
          <div className="account-actions">
            <details className="account-details">
              <summary>Account details</summary>
              <div className="account-card">
                <strong>Account ID</strong>
                <code>{state.accountId}</code>
                <p>Share this ID with your school administrator for onboarding.</p>
              </div>
            </details>
            <button className="secondary-button" onClick={() => void authenticate(signOut)}>
              Sign out
            </button>
          </div>
        )}
      </header>

      <main className="workspace">
        {state.status === 'loading' && (
          <p role="status">Checking your session...</p>
        )}

        {state.status === 'signed-out' && (
          <section className="sign-in">
            <h1>Welcome to Learning Intelligence.</h1>
            <p>Access your curricula, personalized practice and learning progress.</p>

            <button className="primary-button" onClick={() => void authenticate(signIn)}>
              Sign in
            </button>
          </section>
        )}

        {state.status === 'error' && (
          <section role="alert">
            <h1>Unable to load your workspace</h1>
            <p>{state.message}</p>

            <button className="primary-button" onClick={() => window.location.reload()}>
              Retry
            </button>
          </section>
        )}

        {state.status === 'ready' && (
          <>
            <nav className="workspace-navigation persona-navigation" aria-label="Workspaces">
              {personas.map((persona) => (
                <button
                  key={personaKey(persona)}
                  aria-pressed={!showQuestions && !showCurricula && activePersona === persona}
                  onClick={() => setWorkspace(personaKey(persona))}
                >
                  {personaLabel(persona)}
                </button>
              ))}
              {canAuthorCurriculum && (
                <button aria-pressed={showCurricula} onClick={() => setWorkspace('curricula')}>
                  Curricula
                </button>
              )}
              <button
                aria-pressed={showQuestions}
                onClick={() => setWorkspace('questions')}
              >
                Question Bank
              </button>
            </nav>

            {showQuestions ? <QuestionBank /> : showCurricula ? <CurriculumManager /> : (
              activePersona?.role === 'student' ? <MyLearning learners={students} />
                : activePersona?.role === 'parent' ? <LearnerBrowser learners={managed} />
                  : activePersona?.role === 'teacher' || activePersona?.role === 'administrator'
                    ? <SchoolDashboard key={personaKey(activePersona)} persona={activePersona} />
                    : <p className="empty-state">No learning or school role is assigned to this account.</p>
            )}
            {activePersona && !showQuestions && !showCurricula && <DemoFeedback key={personaKey(activePersona)} perspective={activePersona.role} />}
          </>
        )}

        {actionError && <p className="error-message" role="alert">{actionError}</p>}
      </main>
    </>
  )
}
