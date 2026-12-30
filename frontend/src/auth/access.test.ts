import { describe, expect, it } from 'vitest'

import { canAccessRoute } from './access.ts'
import type { AuthSession } from './sessionStore.ts'

function session(
  actor_type: AuthSession['actor_type'],
  session_stage: AuthSession['session_stage'],
): AuthSession {
  return {
    access_token: 'test-token',
    actor_type,
    expires_in: 900,
    profile: null,
    session_stage,
    token_type: 'bearer',
    user: null,
  }
}

describe('route access policy', () => {
  it('keeps pending elders on consent and denies them active or editor routes', () => {
    const pending = session('elder', 'consent_pending')

    expect(canAccessRoute(pending, 'elder-pending')).toBe(true)
    expect(canAccessRoute(pending, 'elder-active')).toBe(false)
    expect(canAccessRoute(pending, 'elder-read-only')).toBe(false)
    expect(canAccessRoute(pending, 'companion-editor')).toBe(false)
  })

  it('allows active elders read-only routes but not companion editors', () => {
    const elder = session('elder', 'full')

    expect(canAccessRoute(elder, 'elder-active')).toBe(true)
    expect(canAccessRoute(elder, 'elder-read-only')).toBe(true)
    expect(canAccessRoute(elder, 'companion-editor')).toBe(false)
  })

  it('allows companions editor and read-only routes but not elder-only routes', () => {
    const companion = session('companion', 'full')

    expect(canAccessRoute(companion, 'companion')).toBe(true)
    expect(canAccessRoute(companion, 'companion-editor')).toBe(true)
    expect(canAccessRoute(companion, 'elder-read-only')).toBe(true)
    expect(canAccessRoute(companion, 'elder-active')).toBe(false)
    expect(canAccessRoute(companion, 'elder-pending')).toBe(false)
  })
})
