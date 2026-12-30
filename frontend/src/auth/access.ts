import type { AuthSession } from './sessionStore.ts'

export type RouteAccess =
  | 'companion'
  | 'companion-editor'
  | 'elder-pending'
  | 'elder-active'
  | 'elder-read-only'

export function canAccessRoute(
  session: AuthSession,
  access: RouteAccess,
): boolean {
  if (access === 'elder-pending') {
    return (
      session.actor_type === 'elder' &&
      session.session_stage === 'consent_pending'
    )
  }
  if (access === 'elder-active') {
    return session.actor_type === 'elder' && session.session_stage === 'full'
  }
  if (access === 'elder-read-only') {
    return (
      session.actor_type === 'companion' ||
      (session.actor_type === 'elder' && session.session_stage === 'full')
    )
  }
  return session.actor_type === 'companion' && session.session_stage === 'full'
}
