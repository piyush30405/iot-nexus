import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";

import { api } from "../../api/client";
import { ROLE_LABELS, ROLES, type Member, type Page } from "../../api/types";
import { can } from "../../auth/session";
import { DataState } from "../../components/DataState";
import { FormError } from "../../components/FormError";
import { errorText, useCurrentOrg } from "./useOrg";

export function MembersPage() {
  const { orgId, membership, session } = useCurrentOrg();
  const client = useQueryClient();
  const members = useInfiniteQuery({
    queryKey: ["members", orgId],
    queryFn: ({ pageParam }) =>
      api<Page<Member>>(`/api/v1/orgs/${orgId}/members?limit=50${pageParam ? `&cursor=${pageParam}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const update = useMutation({
    mutationFn: (v: { member: Member; change: { role: string } | { status: string } }) =>
      api<Member>(`/api/v1/orgs/${orgId}/members/${v.member.membership_id}`, {
        method: "PATCH",
        body: v.change,
        ifMatch: v.member.version,
      }),
    onSettled: () => client.invalidateQueries({ queryKey: ["members", orgId] }),
  });
  const items = members.data?.pages.flatMap((p) => p.items) ?? [];
  const canRole = can(membership, "member.update_role");
  const canDeactivate = can(membership, "member.deactivate");

  return (
    <section aria-labelledby="members-title">
      <h1 id="members-title">Members</h1>
      <FormError error={update.error} />
      <DataState
        status={
          members.isPending ? "loading" : members.isError ? "error" : items.length ? "success" : "empty"
        }
        subject="members"
        errorMessage={errorText(members.error, "member list")}
        onRetry={() => void members.refetch()}
      >
        <table>
          <caption className="visually-hidden">Organisation members</caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">E-mail</th>
              <th scope="col">Role</th>
              <th scope="col">Status</th>
              {(canRole || canDeactivate) && <th scope="col">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {items.map((m) => {
              const self = m.user_id === session?.user.id;
              return (
                <tr key={m.membership_id}>
                  <td>{m.display_name}</td>
                  <td>{m.email}</td>
                  <td>
                    {canRole && !self && m.status === "active" ? (
                      <select
                        aria-label={`Role of ${m.display_name}`}
                        value={m.role}
                        onChange={(e) => {
                          update.mutate({ member: m, change: { role: e.target.value } });
                        }}
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {ROLE_LABELS[r]}
                          </option>
                        ))}
                      </select>
                    ) : (
                      (ROLE_LABELS[m.role] ?? m.role)
                    )}
                  </td>
                  <td>{m.status === "active" ? "Active" : "Deactivated"}</td>
                  {(canRole || canDeactivate) && (
                    <td>
                      {canDeactivate && !self && (
                        <button
                          type="button"
                          onClick={() => {
                            update.mutate({
                              member: m,
                              change: { status: m.status === "active" ? "deactivated" : "active" },
                            });
                          }}
                        >
                          {m.status === "active"
                            ? `Deactivate ${m.display_name}`
                            : `Reactivate ${m.display_name}`}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
        {members.hasNextPage && (
          <button type="button" onClick={() => void members.fetchNextPage()}>
            Load more
          </button>
        )}
      </DataState>
    </section>
  );
}
