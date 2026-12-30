import { StrictMode } from 'react'
import { BrowserRouter } from 'react-router-dom'
import { createRoot } from 'react-dom/client'
import App from './App'
import type { AppState } from './App'
import { initializeAuth } from './services/auth'
import { initializeAccount, loadLearners, loadPersonas } from './services/api'
import './index.css'

const root = createRoot(document.getElementById('root')!)

function render(state: AppState) {
  root.render(
    <StrictMode>
      <BrowserRouter key={state.status}><App state={state} /></BrowserRouter>
    </StrictMode>,
  )
}

async function bootstrap() {
  render({ status: 'loading' })

  try {
    const authenticated = await initializeAuth()

    if (!authenticated) {
      render({ status: 'signed-out' })
      return
    }

    const account = await initializeAccount()
    const learners = await loadLearners(account.account_id)
    const personas = await loadPersonas()
    render({ status: 'ready', accountId: account.account_id, learners, personas })
  } catch (error) {
    render({
      status: 'error',
      message: error instanceof Error ? error.message : 'Unexpected error',
    })
  }
}

void bootstrap()