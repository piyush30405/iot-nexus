import { useParams } from "react-router";

import { useSession } from "../../auth/session";

/** The org in the URL and the caller's membership in it (permissions are UI hints; the server decides). */
export function useCurrentOrg() {
  const { orgId = "" } = useParams();
  const session = useSession();
  const membership = session.data?.memberships.find((m) => m.organization_id === orgId);
  return { orgId, membership, session: session.data };
}

export function errorText(error: unknown, subject: string): string {
  const code = (error as { code?: string } | null)?.code;
  if (code === "resource_not_found") return `This ${subject} was not found, or you do not have access to it.`;
  if (code === "permission_denied") return "You do not have permission to view this.";
  if (code === "org_suspended") return "This organisation is suspended.";
  return `Could not load the ${subject}.`;
}
