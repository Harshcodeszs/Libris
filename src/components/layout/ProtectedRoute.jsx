import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'

export default function ProtectedRoute({ roles, step, integrated = false, children }) {
  const { user, status, destination, mayEnterStep } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return <p role="status" className="container-page py-10 text-sm text-ink-muted">Checking your session…</p>
  }
  if (status === 'unavailable') {
    return <p role="alert" className="container-page py-10 text-sm text-ink-muted">Cannot verify your session. Check your connection and reload.</p>
  }
  if (step && mayEnterStep(step)) return children
  if (status === 'restricted') {
    return <Navigate to={destination} replace />
  }
  if (status !== 'full' || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (step) return <Navigate to={destination} replace />

  if (roles && !roles.includes(user.role)) {
    return <Navigate to="/403" replace />
  }
  if (roles && !integrated) {
    return (
      <section className="card mx-auto max-w-xl p-6 sm:p-8" aria-labelledby="domain-integration-title">
        <h1 id="domain-integration-title" className="font-display text-2xl font-semibold text-ink">
          Domain integration pending
        </h1>
        <p className="mt-3 text-sm leading-relaxed text-ink-muted">
          Your sign-in and profile use the backend. Library records here are browser-local data,
          not connected to your backend account. These screens are temporarily unavailable to
          prevent showing or changing another person’s local records.
        </p>
      </section>
    )
  }

  return children
}
