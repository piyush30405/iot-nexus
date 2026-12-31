import { useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, Outlet, useMatch, useNavigate } from "react-router";

import { api } from "../api/client";
import { can, homePath, nextStep, useSession } from "../auth/session";

export function HomeRedirect() {
  const session = useSession();
  if (session.isPending) return <p role="status">Loading…</p>;
  if (nextStep(session.data ?? null) !== "ready" || !session.data) return <Navigate to="/login" replace />;
  return <Navigate to={homePath(session.data)} replace />;
}

function OrgNav() {
  const session = useSession();
  const navigate = useNavigate();
  const match = useMatch("/orgs/:orgId/*");
  const orgId = match?.params.orgId;
  const data = session.data;
  if (!data || nextStep(data) !== "ready") return null;
  const membership = data.memberships.find((m) => m.organization_id === orgId);
  return (
    <>
      {data.memberships.length > 0 && (
        <li>
          <label htmlFor="org-switcher">Organisation</label>
          <select
            id="org-switcher"
            value={orgId ?? ""}
            onChange={(e) => void navigate(`/orgs/${e.target.value}`)}
          >
            {!orgId && <option value="">Choose…</option>}
            {data.memberships.map((m) => (
              <option key={m.organization_id} value={m.organization_id}>
                {m.organization_name}
              </option>
            ))}
          </select>
        </li>
      )}
      {orgId && membership && (
        <>
          <li>
            <NavLink to={`/orgs/${orgId}`} end>
              Overview
            </NavLink>
          </li>
          <li>
            <NavLink to={`/orgs/${orgId}/members`}>Members</NavLink>
          </li>
          {can(membership, "member.invite") && (
            <li>
              <NavLink to={`/orgs/${orgId}/invitations`}>Invitations</NavLink>
            </li>
          )}
          {can(membership, "audit.read") && (
            <li>
              <NavLink to={`/orgs/${orgId}/audit`}>Audit log</NavLink>
            </li>
          )}
        </>
      )}
      {data.user.is_platform_admin && (
        <li>
          <NavLink to="/platform">Platform</NavLink>
        </li>
      )}
      <li>
        <NavLink to="/account">Account</NavLink>
      </li>
    </>
  );
}

export function AppShell() {
  const session = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  async function signOut() {
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } finally {
      client.clear();
      await navigate("/login");
    }
  }
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to main content
      </a>
      <header className="shell-header">
        <span className="brand">IoT Nexus</span>
        <span className="build-badge">{import.meta.env.DEV ? "Development build" : "Production build"}</span>
        {session.data && (
          <span className="user-menu">
            <span>{session.data.user.display_name}</span>
            <button type="button" onClick={() => void signOut()}>
              Sign out
            </button>
          </span>
        )}
      </header>
      <div className="shell-body">
        <nav className="shell-nav" aria-label="Primary">
          <ul>
            <OrgNav />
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
