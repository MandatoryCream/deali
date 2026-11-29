import { apiUrl } from './format'

let csrfToken: string | null = null

async function fetchCsrfToken(): Promise<string> {
  if (csrfToken) return csrfToken

  const response = await fetch(apiUrl('auth/csrf/'), {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new Error('No pudimos preparar la sesión. Recarga la página.')
  }

  const payload = (await response.json()) as { csrfToken?: string }
  if (!payload.csrfToken) {
    throw new Error('No pudimos preparar la sesión. Recarga la página.')
  }
  csrfToken = payload.csrfToken
  return csrfToken
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  authenticated = false,
): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (authenticated && !['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) {
    headers.set('X-CSRFToken', await fetchCsrfToken())
  }

  const response = await fetch(apiUrl(path), {
    ...init,
    headers,
    credentials: 'same-origin',
  })

  if (response.status === 204) return undefined as T

  const payload = (await response.json().catch(() => null)) as
    | { detail?: string }
    | null
  if (!response.ok) {
    throw new Error(payload?.detail || 'No pudimos completar la solicitud.')
  }
  return payload as T
}

export function resetCsrfToken() {
  csrfToken = null
}
