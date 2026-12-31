import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";

import { api } from "../../api/client";
import type { Org } from "../../api/types";
import { can } from "../../auth/session";
import { DataState } from "../../components/DataState";
import { FormError } from "../../components/FormError";
import { errorText, useCurrentOrg } from "./useOrg";
import { formValue } from "../../components/forms";

export function OrgPage() {
  const { orgId, membership } = useCurrentOrg();
  const client = useQueryClient();
  const org = useQuery({ queryKey: ["org", orgId], queryFn: () => api<Org>(`/api/v1/orgs/${orgId}`) });
  const [editing, setEditing] = useState(false);
  const save = useMutation({
    mutationFn: (name: string) =>
      api<Org>(`/api/v1/orgs/${orgId}`, { method: "PATCH", body: { name }, ifMatch: org.data?.version ?? 0 }),
    onSuccess: async () => {
      setEditing(false);
      await client.invalidateQueries({ queryKey: ["org", orgId] });
      await client.invalidateQueries({ queryKey: ["session"] });
    },
  });

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(formValue(new FormData(event.currentTarget), "name"));
  }

  return (
    <section aria-labelledby="org-title">
      <h1 id="org-title">Organisation</h1>
      <DataState
        status={org.isPending ? "loading" : org.isError ? "error" : "success"}
        subject="organisation"
        errorMessage={errorText(org.error, "organisation")}
        onRetry={() => void org.refetch()}
      >
        {org.data && !editing && (
          <dl className="facts">
            <dt>Name</dt>
            <dd>{org.data.name}</dd>
            <dt>Identifier</dt>
            <dd>
              <code>{org.data.slug}</code>
            </dd>
            <dt>Status</dt>
            <dd>{org.data.status === "active" ? "Active" : "Suspended"}</dd>
            <dt>Your role</dt>
            <dd>{membership?.role ?? "—"}</dd>
          </dl>
        )}
        {org.data && can(membership, "org.update") && !editing && (
          <button
            type="button"
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit name
          </button>
        )}
        {org.data && editing && (
          <form onSubmit={onSubmit}>
            <label htmlFor="org-name">Organisation name</label>
            <input id="org-name" name="name" defaultValue={org.data.name} maxLength={100} required />
            <FormError error={save.error} />
            <button type="submit" disabled={save.isPending}>
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                setEditing(false);
              }}
            >
              Cancel
            </button>
          </form>
        )}
      </DataState>
    </section>
  );
}
