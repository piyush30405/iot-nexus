import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { DataState } from "../../components/DataState";
import { StatusBadge, type Tone } from "../../components/StatusBadge";
import { fetchReadiness } from "./api";

export const POLL_INTERVAL_MS = 10_000;
export const STALE_AFTER_MS = 30_000;

const CHECK_LABELS: Record<string, string> = { database: "Database", migrations: "Schema migrations" };
const VALUE_LABELS: Record<string, { label: string; tone: Tone }> = {
  ok: { label: "OK", tone: "ok" },
  at_head: { label: "Up to date", tone: "ok" },
  unreachable: { label: "Unreachable", tone: "error" },
  behind: { label: "Behind (migration pending)", tone: "warn" },
  not_initialised: { label: "Not initialised", tone: "warn" },
};

/** Data is stale when the last successful check is too old, or when the latest refresh failed. */
export function isStale(lastSuccessAt: number, now: number, latestRefreshFailed: boolean): boolean {
  return latestRefreshFailed || now - lastSuccessAt > STALE_AFTER_MS;
}

function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => {
      setNow(Date.now());
    }, intervalMs);
    return () => {
      clearInterval(id);
    };
  }, [intervalMs]);
  return now;
}

export function HealthPage() {
  const query = useQuery({
    queryKey: ["readiness"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    refetchInterval: POLL_INTERVAL_MS,
  });
  const now = useNow(5_000);
  const refresh = () => void query.refetch();

  const status = query.isPending ? "loading" : query.data ? "success" : "error";
  const checks = query.data ? Object.entries(query.data.readiness.checks) : [];
  const checkedAt = new Date(query.dataUpdatedAt);
  const stale = query.data !== undefined && isStale(query.dataUpdatedAt, now, query.isError);
  const staleMessage = stale
    ? `This status may be out of date: the last successful check was at ${checkedAt.toLocaleTimeString()}.` +
      (query.isError ? ` The latest check failed: ${query.error.message}` : "")
    : undefined;

  return (
    <>
      <h1>System health</h1>
      <p className="muted">
        Live readiness of the API process and its dependencies, read from <code>/readyz</code> every{" "}
        {POLL_INTERVAL_MS / 1000} seconds.
      </p>
      <DataState
        status={status}
        subject="system health"
        errorMessage={query.error?.message}
        onRetry={refresh}
        staleMessage={staleMessage}
      >
        {query.data && (
          <section aria-labelledby="api-readiness" className="card">
            <div className="card-header">
              <h2 id="api-readiness">API</h2>
              {query.data.readiness.status === "ready" ? (
                <StatusBadge tone="ok" label="Ready" />
              ) : (
                <StatusBadge tone="warn" label="Not ready" />
              )}
            </div>
            <p className="muted">
              Process role: <code>{query.data.readiness.role}</code>
            </p>
            {checks.length === 0 ? (
              <p className="muted">The API reported no dependency checks.</p>
            ) : (
              <table>
                <caption>Dependency checks reported by the API</caption>
                <thead>
                  <tr>
                    <th scope="col">Check</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {checks.map(([name, value]) => {
                    const shown = VALUE_LABELS[value] ?? { label: value, tone: "neutral" as const };
                    return (
                      <tr key={name}>
                        <th scope="row">{CHECK_LABELS[name] ?? name}</th>
                        <td>
                          <StatusBadge tone={shown.tone} label={shown.label} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            <div className="card-footer">
              <p className="muted">
                Last checked: <time dateTime={checkedAt.toISOString()}>{checkedAt.toLocaleString()}</time>
              </p>
              <button type="button" onClick={refresh} disabled={query.isFetching}>
                {query.isFetching ? "Checking…" : "Check now"}
              </button>
            </div>
          </section>
        )}
      </DataState>
    </>
  );
}
