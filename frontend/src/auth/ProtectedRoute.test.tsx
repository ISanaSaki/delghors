import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'

import { ProtectedRoute } from './ProtectedRoute.tsx'
import { AuthContext, type AuthState } from './context.ts'
import type { AuthSession } from './sessionStore.ts'

const activeElder: AuthSession = {
  access_token: 'test-token',
  actor_type: 'elder',
  expires_in: 900,
  profile: null,
  session_stage: 'full',
  token_type: 'bearer',
  user: null,
}

function renderWithSession(initialPath: string, state: AuthState) {
  return render(
    <AuthContext.Provider value={{ state }}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route
            element={<ProtectedRoute access="companion-editor" />}
            path="/profiles/:profileId/edit"
          >
            <Route element={<p>ویرایش پروفایل</p>} index />
          </Route>
          <Route element={<p>خانه‌ی سالمند</p>} path="/elder" />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

describe('ProtectedRoute', () => {
  it('redirects an active elder away from companion editor routes', () => {
    renderWithSession('/profiles/profile-id/edit', {
      status: 'authenticated',
      session: activeElder,
    })

    expect(screen.getByText('خانه‌ی سالمند')).toBeInTheDocument()
    expect(screen.queryByText('ویرایش پروفایل')).not.toBeInTheDocument()
  })
})
