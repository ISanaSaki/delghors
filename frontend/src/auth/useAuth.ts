import { useContext } from 'react'

import { AuthContext } from './context.ts'
import type { AuthState } from './context.ts'

export function useAuth(): AuthState {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider.')
  return context.state
}
