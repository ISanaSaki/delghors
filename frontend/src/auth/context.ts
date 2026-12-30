import { createContext } from 'react'

import type { AuthSession } from './sessionStore.ts'

export type AuthState =
  | { status: 'loading' }
  | { status: 'anonymous' }
  | { status: 'unavailable' }
  | { status: 'authenticated'; session: AuthSession }

export type AuthContextValue = { state: AuthState }

export const AuthContext = createContext<AuthContextValue | null>(null)
