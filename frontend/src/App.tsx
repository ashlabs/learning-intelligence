import { useState } from 'react'
import type { Learner } from './services/api'
import { signIn, signOut } from './services/auth'
import './App.css'
import LearnerBrowser from './components/LearnerBrowser'
import QuestionBank from './components/QuestionBank'

export type AppState =
  | { status: 'loading' }
  | { status: 'signed-out' }
  | { status: 'ready'; learners: Learner[] }
  | { status: 'error'; message: string }

export default function App({ state }: { state: AppState }) {
  const [actionError, setActionError] = useState('')
  const [workspace, setWorkspace] = useState<'learners' | 'questions'>('learners')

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
              <button
                aria-pressed={workspace === 'learners'}
                onClick={() => setWorkspace('learners')}
              >
                Learners
              </button>

              <button
                aria-pressed={workspace === 'questions'}
                onClick={() => setWorkspace('questions')}
              >
                Question Bank
              </button>
            </nav>

            {workspace === 'learners' ? (
              <LearnerBrowser learners={state.learners} />
            ) : (
              <QuestionBank />
            )}
          </>
        )}

        {actionError && <p className="error-message" role="alert">{actionError}</p>}
      </main>
    </>
  )
}