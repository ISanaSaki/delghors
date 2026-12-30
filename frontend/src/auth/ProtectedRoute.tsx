import { Navigate, Outlet } from 'react-router-dom'

import { useAuth } from './useAuth.ts'
import { canAccessRoute, type RouteAccess } from './access.ts'

export function ProtectedRoute({ access }: { access: RouteAccess }) {
  const state = useAuth()

  if (state.status === 'loading') {
    return (
      <main className="page-frame">
        <p aria-live="polite" className="route-status" role="status">
          در حال بررسی نشست…
        </p>
      </main>
    )
  }

  if (state.status === 'unavailable') {
    return (
      <main className="page-frame">
        <p className="route-status" role="alert">
          بررسی نشست انجام نشد. اتصال را بررسی و دوباره تلاش کنید.
        </p>
        <button
          className="button"
          onClick={() => window.location.reload()}
          type="button"
        >
          تلاش دوباره
        </button>
      </main>
    )
  }

  if (state.status === 'anonymous') return <Navigate replace to="/" />
  if (canAccessRoute(state.session, access)) return <Outlet />

  const destination =
    state.session.actor_type === 'elder'
      ? state.session.session_stage === 'consent_pending'
        ? '/elder/consent'
        : '/elder'
      : '/companion'
  return <Navigate replace to={destination} />
}
