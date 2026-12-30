import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiFetch, ApiError, logoutSession } from './client.ts'
import { getSession, setSession } from '../auth/sessionStore.ts'
import type { AuthSession } from '../auth/sessionStore.ts'

function session(access_token: string): AuthSession {
  return {
    access_token,
    actor_type: 'companion',
    expires_in: 900,
    profile: null,
    session_stage: 'full',
    token_type: 'bearer',
    user: null,
  }
}

afterEach(() => {
  setSession(null)
  vi.unstubAllGlobals()
  document.cookie = 'dg_csrf=; Max-Age=0; path=/'
})

describe('API client', () => {
  it('refreshes once with CSRF and retries an unauthorized request', async () => {
    document.cookie = 'dg_csrf=csrf-test; path=/'
    setSession(session('expired-token'))
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(
        Response.json({
          ...session('fresh-token'),
        }),
      )
      .mockResolvedValueOnce(Response.json({ actor_type: 'companion' }))
    vi.stubGlobal('fetch', fetchMock)

    const response = await apiFetch('/api/v1/auth/me')

    expect(response.status).toBe(200)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toBeInstanceOf(Headers)
    const refreshInit = fetchMock.mock.calls[1]?.[1]
    expect(new Headers(refreshInit?.headers).get('X-CSRF-Token')).toBe(
      'csrf-test',
    )
    expect(new Headers(fetchMock.mock.calls[2]?.[1]?.headers).get('Authorization'))
      .toBe('Bearer fresh-token')
    expect(fetchMock.mock.calls[1]?.[1]?.credentials).toBe('include')
  })

  it('surfaces the API error envelope without replacing its details', async () => {
    setSession(session('valid-token'))
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        Response.json(
          {
            error: {
              code: 'forbidden',
              details: { reason: 'read_only' },
              message: 'اجازه‌ی این کار را ندارید.',
            },
          },
          { status: 403 },
        ),
      ),
    )

    await expect(apiFetch('/api/v1/care-profiles')).rejects.toMatchObject({
      code: 'forbidden',
      details: { reason: 'read_only' },
      message: 'اجازه‌ی این کار را ندارید.',
      status: 403,
    } satisfies Partial<ApiError>)
  })

  it('sends CSRF on logout and clears the in-memory session after success', async () => {
    document.cookie = 'dg_csrf=csrf-test; path=/'
    setSession(session('valid-token'))
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)

    await logoutSession()

    const request = fetchMock.mock.calls[0]?.[1]
    expect(new Headers(request?.headers).get('X-CSRF-Token')).toBe('csrf-test')
    expect(request?.body).toBe('{"confirm_no_manager":false}')
    expect(getSession()).toBeNull()
  })
})
