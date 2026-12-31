import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent } from "react";

import { api } from "../../api/client";
import { ROLE_LABELS, ROLES, type Invitation } from "../../api/types";
import { can } from "../../auth/session";
import { DataState } from "../../components/DataState";
import { FormError } from "../../components/FormError";
import { errorText, useCurrentOrg } from "./useOrg";
import { formValue } from "../../components/forms";

function state(i: Invitation): string {
  if (i.accepted_at) return "Accepted";
  if (i.revoked_at) return "Revoked";
  if (new Date(i.expires_at) < new Date()) return "Expired";
  return i.delivery_status === "failed" ? "Open (e-mail failed)" : "Open";
}

export function InvitationsPage() {
  const { orgId, membership } = useCurrentOrg();
  const client = useQueryClient();
  const key = ["invitations", orgId];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<Invitation[]>(`/api/v1/orgs/${orgId}/invitations`),
  });
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const create = useMutation({
    mutationFn: (body: { email: string; role: string }) =>
      api<Invitation>(`/api/v1/orgs/${orgId}/invitations`, { method: "POST", body }),
    onSuccess: refresh,
  });
  const act = useMutation({
    mutationFn: (v: { id: string; action: "revoke" | "resend" }) =>
      v.action === "revoke"
        ? api(`/api/v1/orgs/${orgId}/invitations/${v.id}`, { method: "DELETE" })
        : api(`/api/v1/orgs/${orgId}/invitations/${v.id}/resend`, { method: "POST" }),
    onSettled: refresh,
  });

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    create.mutate(
      { email: formValue(data, "email"), role: formValue(data, "role") },
      {
        onSuccess: () => {
          form.reset();
        },
      },
    );
  }

  return (
    <section aria-labelledby="inv-title">
      <h1 id="inv-title">Invitations</h1>
      <form onSubmit={onSubmit} className="inline-form" aria-label="Invite a member">
        <label htmlFor="inv-email">E-mail</label>
        <input id="inv-email" name="email" type="email" required />
        <label htmlFor="inv-role">Role</label>
        <select id="inv-role" name="role" defaultValue="analyst">
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABELS[r]}
            </option>
          ))}
        </select>
        <button type="submit" disabled={create.isPending}>
          Send invitation
        </button>
      </form>
      <FormError error={create.error ?? act.error} />
      <DataState
        status={list.isPending ? "loading" : list.isError ? "error" : list.data.length ? "success" : "empty"}
        subject="invitations"
        errorMessage={errorText(list.error, "invitation list")}
        onRetry={() => void list.refetch()}
      >
        <table>
          <caption className="visually-hidden">Invitations</caption>
          <thead>
            <tr>
              <th scope="col">E-mail</th>
              <th scope="col">Role</th>
              <th scope="col">State</th>
              <th scope="col">Expires</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {list.data?.map((i) => (
              <tr key={i.id}>
                <td>{i.email}</td>
                <td>{ROLE_LABELS[i.role] ?? i.role}</td>
                <td>{state(i)}</td>
                <td>{new Date(i.expires_at).toLocaleString()}</td>
                <td>
                  {state(i).startsWith("Open") || state(i) === "Expired" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          act.mutate({ id: i.id, action: "resend" });
                        }}
                      >
                        Re-send to {i.email}
                      </button>
                      {can(membership, "invitation.revoke") && (
                        <button
                          type="button"
                          onClick={() => {
                            act.mutate({ id: i.id, action: "revoke" });
                          }}
                        >
                          Revoke {i.email}
                        </button>
                      )}
                    </>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataState>
    </section>
  );
}
