import { useState } from 'react'
import type { LearnerProfile } from './services/api'
import { signIn, signOut } from './services/auth'
import './App.css'
import LearnerBrowser from './components/LearnerBrowser'
import MyLearning from './components/MyLearning'
import QuestionBank from './components/QuestionBank'

export type AppState =
  | { status: 'loading' }
  | { status: 'signed-out' }
  | { status: 'ready'; learners: LearnerProfile[] }
  | { status: 'error'; message: string }

export default function App({ state }: { state: AppState }) {
  const [actionError, setActionError] = useState('')
  const [workspace, setWorkspace] = useState<'learning' | 'managed' | 'questions' | null>(null)
  const learners = state.status === 'ready' ? state.learners : []
  const students = learners.filter((learner) =>
    learner.status === 'active' && learner.access_roles.includes('student'),
  )
  const managed = learners.filter((learner) => learner.access_roles.includes('parent'))
  const activeWorkspace = workspace ?? (students.length > 0 ? 'learning' : 'managed')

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
          <button className="secondary-button" onClick={() => void authenticate(signOut)}>
            Sign out
          </button>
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
            <nav className="workspace-navigation" aria-label="Workspace">
              {students.length > 0 && (
                <button
                  aria-pressed={activeWorkspace === 'learning'}
                  onClick={() => setWorkspace('learning')}
                >
                  My Learning
                </button>
              )}

              {(managed.length > 0 || students.length === 0) && (
                <button
                  aria-pressed={activeWorkspace === 'managed'}
                  onClick={() => setWorkspace('managed')}
                >
                  Managed learners
                </button>
              )}

              <button
                aria-pressed={activeWorkspace === 'questions'}
                onClick={() => setWorkspace('questions')}
              >
                Question Bank
              </button>
            </nav>

            {activeWorkspace === 'learning' && <MyLearning learners={students} />}
            {activeWorkspace === 'managed' && <LearnerBrowser learners={managed} />}
            {activeWorkspace === 'questions' && <QuestionBank />}
          </>
        )}

        {actionError && <p className="error-message" role="alert">{actionError}</p>}
      </main>
    </>
  )
}