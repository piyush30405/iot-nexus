import { NavLink, Outlet } from "react-router";

export function AppShell() {
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to main content
      </a>
      <header className="shell-header">
        <span className="brand">IoT Nexus</span>
        <span className="build-badge">{import.meta.env.DEV ? "Development build" : "Production build"}</span>
      </header>
      <div className="shell-body">
        <nav className="shell-nav" aria-label="Primary">
          <ul>
            <li>
              <NavLink to="/health">System health</NavLink>
            </li>
          </ul>
        </nav>
        <main id="main" className="shell-main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
