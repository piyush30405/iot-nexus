/** Response shapes of the identity and tenancy API (API_SPEC §3). */

export interface Membership {
  organization_id: string;
  organization_name: string;
  organization_status: string;
  role: string;
  permissions: string[];
}

export interface Session {
  user: { id: string; email: string; display_name: string; is_platform_admin: boolean };
  memberships: Membership[];
  mfa: { required: boolean; enrolled: boolean; verified: boolean };
  csrf_token: string;
  idle_expires_at: string;
  absolute_expires_at: string;
  reauth_valid_until: string | null;
}

export interface Org {
  id: string;
  name: string;
  slug: string;
  status: string;
  version: number;
}

export interface Member {
  membership_id: string;
  user_id: string;
  email: string;
  display_name: string;
  role: string;
  status: string;
  created_at: string;
  version: number;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Invitation {
  id: string;
  email: string;
  role: string;
  created_at: string;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  delivery_status: string;
}

export interface AuditEvent {
  id: string;
  occurred_at: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  ip: string | null;
}

export interface PlatformOrg {
  id: string;
  name: string;
  slug: string;
  status: string;
  created_at: string;
  active_members: number;
  version: number;
}

export const ROLES = ["org_admin", "engineer", "operator", "analyst"] as const;
export const ROLE_LABELS: Record<string, string> = {
  org_admin: "Organisation admin",
  engineer: "Engineer",
  operator: "Operator",
  analyst: "Analyst",
};
