import { NavLink, Outlet } from 'react-router'
import SpendBanner from './components/SpendBanner'

export default function AppShell() {
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="nav-bar">
        <NavLink to="/" className="wordmark" translate="no">
          Hisaab
        </NavLink>
        <nav aria-label="Main">
          <NavLink to="/" end className="nav-link">
            Queue
          </NavLink>
          <NavLink to="/dashboard" className="nav-link">
            Dashboard
          </NavLink>
          <NavLink to="/eval" className="nav-link">
            Eval runs
          </NavLink>
        </nav>
      </header>
      <main className="page" id="main" tabIndex={-1}>
        <SpendBanner />
        <Outlet />
      </main>
    </div>
  )
}
