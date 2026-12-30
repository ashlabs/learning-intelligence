import Keycloak from 'keycloak-js'
import { safeReturnPath } from './workspaceRoutes'

export const keycloak = new Keycloak({
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  realm: 'learning-intelligence',
  clientId: 'learning-intelligence-web',
})

const callback = () => window.location.origin + '/'
const returnKey = 'learning-intelligence:return-path'

function rememberPath() {
  const path = safeReturnPath(window.location.pathname, window.location.search)
  if (path) {
    try { window.sessionStorage.setItem(returnKey, path) } catch { /* storage unavailable */ }
  }
}

export async function initializeAuth() {
  rememberPath()
  const authenticated = await keycloak.init({
    redirectUri: callback(),
    onLoad: 'check-sso',
    pkceMethod: 'S256',
    checkLoginIframe: false,
  })
  // A Keycloak round trip may have returned to /. Restore the requested page
  // only after auth initialization, before mounting the ready workspace.
  try {
    const pending = window.sessionStorage.getItem(returnKey)
    if (pending) {
      const url = new URL(pending, window.location.origin)
      const path = url.origin === window.location.origin ? safeReturnPath(url.pathname, url.search) : null
      if (path) window.history.replaceState(window.history.state, '', path)
      if (authenticated) window.sessionStorage.removeItem(returnKey)
    }
  } catch { /* storage unavailable */ }
  return authenticated
}

export function signIn() {
  rememberPath()
  return keycloak.login({
    redirectUri: callback(),
  })
}

export function signOut() {
  try { window.sessionStorage.removeItem(returnKey) } catch { /* storage unavailable */ }
  return keycloak.logout({
    redirectUri: callback(),
  })
}