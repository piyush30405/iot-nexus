import { useInfiniteQuery } from "@tanstack/react-query";

import { api } from "../../api/client";
import type { AuditEvent, Page } from "../../api/types";
import { DataState } from "../../components/DataState";
import { errorText, useCurrentOrg } from "./useOrg";

export function AuditPage() {
  const { orgId } = useCurrentOrg();
  const events = useInfiniteQuery({
    queryKey: ["audit", orgId],
    queryFn: ({ pageParam }) =>
      api<Page<AuditEvent>>(
        `/api/v1/orgs/${orgId}/audit-events?limit=50${pageParam ? `&cursor=${pageParam}` : ""}`,
      ),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = events.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <section aria-labelledby="audit-title">
      <h1 id="audit-title">Audit log</h1>
      <DataState
        status={events.isPending ? "loading" : events.isError ? "error" : items.length ? "success" : "empty"}
        subject="audit events"
        errorMessage={errorText(events.error, "audit log")}
        onRetry={() => void events.refetch()}
      >
        <table>
          <caption className="visually-hidden">Audit events, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Time</th>
              <th scope="col">Action</th>
              <th scope="col">Actor</th>
              <th scope="col">Target</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.id}>
                <td>
                  <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleString()}</time>
                </td>
                <td>
                  <code>{e.action}</code>
                </td>
                <td>{e.actor_type}</td>
                <td>{e.target_type ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {events.hasNextPage && (
          <button type="button" onClick={() => void events.fetchNextPage()}>
            Load older events
          </button>
        )}
      </DataState>
    </section>
  );
}
