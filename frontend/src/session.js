const key = 'folio.session'

export function expiresAt(token) {
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const { exp } = JSON.parse(atob(payload))
    return typeof exp === 'number' && Number.isFinite(exp) ? exp * 1000 : 0
  } catch {
    return 0
  }
}

export function readSession() {
  try {
    const data = JSON.parse(sessionStorage.getItem(key))
    if (typeof data?.username === 'string' && expiresAt(data.token) > Date.now()) return data
    sessionStorage.removeItem(key)
  } catch {
    // The workspace also works when the browser blocks session storage.
  }
  return null
}

export function saveSession(session) {
  try {
    if (session) sessionStorage.setItem(key, JSON.stringify(session))
    else sessionStorage.removeItem(key)
  } catch {
    // Keep the active session in memory when browser storage is unavailable.
  }
}
