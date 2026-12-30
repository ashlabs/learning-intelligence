import { useLocation, useNavigate, useNavigationType } from 'react-router-dom'
import { parseWorkspacePath } from './workspaceRoutes'

export function useWorkspaceNavigation() {
  const location = useLocation()
  const navigate = useNavigate()
  const navigationType = useNavigationType()
  const route = parseWorkspacePath(location.pathname)
  const parts = route?.parts ?? []
  const base = route?.base ?? '/'
  function href(next: readonly string[] = [], search = '') {
    return (base === '/' ? '' : base) + (next.length ? '/' + next.join('/') : '') + search || '/'
  }
  function go(next: readonly string[] = [], search = '', replace = false) {
    // Async save callbacks from an abandoned page must not redirect a new workspace.
    if (window.location.pathname + window.location.search !== location.pathname + location.search) return
    const destination = href(next, search)
    if (destination !== location.pathname + location.search) navigate(destination, { replace })
  }
  return { route, parts, base, href, go, search: location.search, pathname: location.pathname, navigationType }
}
