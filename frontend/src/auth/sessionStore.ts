import type { components } from '../api/schema.ts'

export type AuthSession = components['schemas']['SessionResponse']

type SessionListener = (session: AuthSession | null) => void

let currentSession: AuthSession | null = null
const listeners = new Set<SessionListener>()

export function getSession(): AuthSession | null {
  return currentSession
}

export function setSession(session: AuthSession | null): void {
  currentSession = session
  for (const listener of listeners) {
    listener(session)
  }
}

export function subscribeSession(listener: SessionListener): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
