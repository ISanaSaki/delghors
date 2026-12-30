import { Link, Route, Routes } from 'react-router-dom'

import { ProtectedRoute } from './auth/ProtectedRoute.tsx'
import { Button } from './components/ui/Button.tsx'

function FoundationPage() {
  return (
    <main className="page-frame" id="main-content">
      <header className="app-header">
        <Link aria-label="دل‌قرص، صفحه‌ی آغاز" className="brand" to="/">
          دل‌قرص
        </Link>
      </header>
      <section aria-labelledby="foundation-title" className="welcome-card">
        <p className="eyebrow">همراهی ساده، با خیال آسوده</p>
        <h1 id="foundation-title">زیرساخت برنامه آماده است</h1>
        <p>
          صفحه‌های محصول در گام‌های بعدی و بر پایه‌ی قرارداد پروژه ساخته
          می‌شوند.
        </p>
        <Button onClick={() => window.location.reload()} type="button">
          تازه‌سازی نشست
        </Button>
      </section>
    </main>
  )
}

function MissingRoute() {
  return (
    <main className="page-frame" id="main-content">
      <h1>این صفحه پیدا نشد</h1>
      <Link to="/">بازگشت به آغاز</Link>
    </main>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<FoundationPage />} path="/" />
      <Route
        element={<ProtectedRoute access="companion" />}
        path="/companion/*"
      >
        <Route element={<FoundationPage />} index />
      </Route>
      <Route
        element={<ProtectedRoute access="elder-pending" />}
        path="/elder/consent"
      >
        <Route element={<FoundationPage />} index />
      </Route>
      <Route
        element={<ProtectedRoute access="elder-active" />}
        path="/elder"
      >
        <Route element={<FoundationPage />} index />
      </Route>
      <Route
        element={<ProtectedRoute access="elder-read-only" />}
        path="/profiles/:profileId/read-only/*"
      >
        <Route element={<FoundationPage />} index />
      </Route>
      <Route
        element={<ProtectedRoute access="companion-editor" />}
        path="/profiles/:profileId/edit/*"
      >
        <Route element={<FoundationPage />} index />
      </Route>
      <Route element={<MissingRoute />} path="*" />
    </Routes>
  )
}
