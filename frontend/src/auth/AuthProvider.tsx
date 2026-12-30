import { useEffect, useState, type ReactNode } from 'react'

import { refreshSession } from '../api/client.ts'
import { AuthContext, type AuthState } from './context.ts'
import {
  getSession,
  subscribeSession,
  type AuthSession,
} from './sessionStore.ts'

function stateForSession(session: AuthSession | null): AuthState {
  return session ? { status: 'authenticated', session } : { status: 'anonymous' }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() => {
    const session = getSession()
    return session ? stateForSession(session) : { status: 'loading' }
  })

  useEffect(() => {
    let active = true
    const unsubscribe = subscribeSession((session) => {
      if (active) setState(stateForSession(session))
    })

    void refreshSession()
      .then((session) => {
        if (active) setState(stateForSession(session))
      })
      .catch(() => {
        if (active) setState({ status: 'unavailable' })
      })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  return <AuthContext.Provider value={{ state }}>{children}</AuthContext.Provider>
}
