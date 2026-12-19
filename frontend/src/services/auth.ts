import Keycloak from 'keycloak-js'

export const keycloak = new Keycloak({
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8080',
  realm: 'learning-intelligence',
  clientId: 'learning-intelligence-web',
})

export function initializeAuth() {
  return keycloak.init({
    onLoad: 'check-sso',
    pkceMethod: 'S256',
    checkLoginIframe: false,
  })
}

export function signIn() {
  return keycloak.login({
    redirectUri: `${window.location.origin}/`,
  })
}

export function signOut() {
  return keycloak.logout({
    redirectUri: `${window.location.origin}/`,
  })
}