import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "../api/client";
import type { Membership, Session } from "../api/types";

export const SESSION_KEY = ["session"] as const;

/** The current session, or null when signed out. Other failures surface as errors (never as "signed out"). */
export async function fetchSession(): Promise<Session | null> {
  try {
    return await api<Session>("/api/v1/auth/session");
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function useSession() {
  return useQuery({ queryKey: SESSION_KEY, queryFn: fetchSession, staleTime: 30_000 });
}

export function useRefreshSession() {
  const client = useQueryClient();
  return async () => {
    await client.invalidateQueries({ queryKey: SESSION_KEY });
  };
}

/** Where a session must go next: MFA states grant nothing until complete (P2-1, I-4). */
export function nextStep(session: Session | null): "login" | "mfa-verify" | "mfa-setup" | "ready" {
  if (!session) return "login";
  if (session.mfa.required && !session.mfa.enrolled) return "mfa-setup";
  if (session.mfa.enrolled && !session.mfa.verified) return "mfa-verify";
  return "ready";
}

export function homePath(session: Session): string {
  const first = session.memberships.find((m) => m.organization_status === "active");
  if (first) return `/orgs/${first.organization_id}`;
  return session.user.is_platform_admin ? "/platform" : "/account";
}

/** UI hint only: the server decides every permission (FR-IAM-004). */
export function can(membership: Membership | undefined, permission: string): boolean {
  return membership?.permissions.includes(permission) ?? false;
}
