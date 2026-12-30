import type { components } from './schema.ts'
import { getSession, setSession, type AuthSession } from '../auth/sessionStore.ts'

type ErrorEnvelope = components['schemas']['ErrorEnvelope']

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''
const CSRF_COOKIE_NAME = 'dg_csrf'
const CSRF_HEADER_NAME = 'X-CSRF-Token'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(
    status: number,
    code: string,
    message: string,
    details: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function toApiError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json()
  if (!isRecord(body) || !isRecord(body.error)) {
    throw new Error(`The API returned an invalid error response (${response.status}).`)
  }

  const error = body.error
  if (typeof error.code !== 'string' || typeof error.message !== 'string') {
    throw new Error(`The API returned an invalid error response (${response.status}).`)
  }

  const envelope = body as ErrorEnvelope
  return new ApiError(
    response.status,
    envelope.error.code,
    envelope.error.message,
    envelope.error.details,
  )
}

function csrfToken(): string | null {
  const cookie = document.cookie
    .split('; ')
    .find((part) => part.startsWith(`${CSRF_COOKIE_NAME}=`))
  if (!cookie) return null
  return decodeURIComponent(cookie.slice(CSRF_COOKIE_NAME.length + 1))
}

async function postRefresh(): Promise<AuthSession | null> {
  const csrf = csrfToken()
  if (!csrf) {
    setSession(null)
    return null
  }

  const response = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
    method: 'POST',
    credentials: 'include',
    headers: { [CSRF_HEADER_NAME]: csrf },
  })

  if (response.status === 401) {
    setSession(null)
    return null
  }
  if (!response.ok) throw await toApiError(response)

  const session = (await response.json()) as AuthSession
  setSession(session)
  return session
}

let refreshInFlight: Promise<AuthSession | null> | null = null

export function refreshSession(): Promise<AuthSession | null> {
  if (!refreshInFlight) {
    refreshInFlight = postRefresh().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

async function send(
  path: string,
  init: RequestInit,
  session: AuthSession | null,
): Promise<Response> {
  const headers = new Headers(init.headers)
  if (session) headers.set('Authorization', `Bearer ${session.access_token}`)

  return fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: 'include',
    headers,
  })
}

export async function apiFetch(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const originalResponse = await send(path, init, getSession())
  if (originalResponse.status !== 401) {
    if (!originalResponse.ok) throw await toApiError(originalResponse)
    return originalResponse
  }

  const refreshed = await refreshSession()
  if (!refreshed) throw await toApiError(originalResponse)

  const retryResponse = await send(path, init, refreshed)
  if (retryResponse.status === 401) setSession(null)
  if (!retryResponse.ok) throw await toApiError(retryResponse)
  return retryResponse
}

export async function logoutSession(confirmNoManager = false): Promise<void> {
  const csrf = csrfToken()
  if (!csrf) throw new Error('The CSRF cookie is not available.')

  const response = await apiFetch('/api/v1/auth/logout', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      [CSRF_HEADER_NAME]: csrf,
    },
    body: JSON.stringify({ confirm_no_manager: confirmNoManager }),
  })

  if (response.status !== 204) {
    throw new Error(`The API returned an unexpected logout status (${response.status}).`)
  }
  setSession(null)
}
