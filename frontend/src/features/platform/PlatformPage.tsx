import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent } from "react";

import { api } from "../../api/client";
import type { PlatformOrg } from "../../api/types";
import { DataState } from "../../components/DataState";
import { FormError } from "../../components/FormError";
import { formValue } from "../../components/forms";

/** Platform administration: org metadata only (D-8). No tenant data is shown or reachable from here. */
export function PlatformPage() {
  const client = useQueryClient();
  const orgs = useQuery({
    queryKey: ["platform-orgs"],
    queryFn: () => api<PlatformOrg[]>("/api/v1/platform/orgs"),
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["platform-orgs"] });
  const create = useMutation({
    mutationFn: (body: { name: string; slug: string }) =>
      api<PlatformOrg>("/api/v1/platform/orgs", { method: "POST", body }),
    onSuccess: refresh,
  });
  const status = useMutation({
    mutationFn: (o: PlatformOrg) =>
      api(`/api/v1/platform/orgs/${o.id}`, {
        method: "PATCH",
        body: { status: o.status === "active" ? "suspended" : "active" },
        ifMatch: o.version,
      }),
    onSettled: refresh,
  });
  const invite = useMutation({
    mutationFn: (v: { id: string; email: string }) =>
      api(`/api/v1/platform/orgs/${v.id}/admin-invitations`, { method: "POST", body: { email: v.email } }),
  });

  function onCreate(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    create.mutate(
      { name: formValue(data, "name"), slug: formValue(data, "slug") },
      {
        onSuccess: () => {
          form.reset();
        },
      },
    );
  }

  function onInvite(event: SubmitEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const form = event.currentTarget;
    invite.mutate(
      { id, email: formValue(new FormData(form), "email") },
      {
        onSuccess: () => {
          form.reset();
        },
      },
    );
  }

  return (
    <section aria-labelledby="platform-title">
      <h1 id="platform-title">Platform administration</h1>
      <form onSubmit={onCreate} className="inline-form" aria-label="Create organisation">
        <label htmlFor="org-name">Name</label>
        <input id="org-name" name="name" maxLength={100} required />
        <label htmlFor="org-slug">Identifier</label>
        <input id="org-slug" name="slug" pattern="[a-z0-9][a-z0-9-]{1,62}" required />
        <button type="submit">Create organisation</button>
      </form>
      <FormError error={create.error ?? status.error ?? invite.error} />
      {invite.isSuccess && <p role="status">Administrator invitation sent.</p>}
      <DataState
        status={orgs.isPending ? "loading" : orgs.isError ? "error" : orgs.data.length ? "success" : "empty"}
        subject="organisations"
        onRetry={() => void orgs.refetch()}
      >
        <table>
          <caption className="visually-hidden">Organisations</caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Identifier</th>
              <th scope="col">Status</th>
              <th scope="col">Active members</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {orgs.data?.map((o) => (
              <tr key={o.id}>
                <td>{o.name}</td>
                <td>
                  <code>{o.slug}</code>
                </td>
                <td>{o.status === "active" ? "Active" : "Suspended"}</td>
                <td>{o.active_members}</td>
                <td>
                  <button
                    type="button"
                    onClick={() => {
                      status.mutate(o);
                    }}
                  >
                    {o.status === "active" ? `Suspend ${o.name}` : `Reactivate ${o.name}`}
                  </button>
                  <form
                    onSubmit={(e) => {
                      onInvite(e, o.id);
                    }}
                    className="inline-form"
                    aria-label={`Invite admin to ${o.name}`}
                  >
                    <label htmlFor={`invite-${o.id}`}>Admin e-mail</label>
                    <input id={`invite-${o.id}`} name="email" type="email" required />
                    <button type="submit">Invite admin</button>
                  </form>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataState>
    </section>
  );
}
