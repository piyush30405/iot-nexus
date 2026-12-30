/** Client for the backend readiness endpoint (FR-OPS-002). The response is validated at runtime: it crosses a
 * trust boundary, and a malformed body must never be rendered as if it were a real status. */

export interface Readiness {
  status: "ready" | "not_ready";
  role: string;
  checks: Readonly<Record<string, string>>;
}

export interface ReadinessResult {
  httpStatus: 200 | 503;
  readiness: Readiness;
}

export class ReadinessError extends Error {}

export const REQUEST_TIMEOUT_MS = 5_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseReadiness(body: unknown): Readiness {
  if (!isRecord(body)) throw new ReadinessError("The API returned an unexpected response.");
  const { status, role, checks } = body;
  if (status !== "ready" && status !== "not_ready")
    throw new ReadinessError("The API returned an unknown status.");
  if (typeof role !== "string") throw new ReadinessError("The API returned an unexpected response.");
  if (!isRecord(checks) || !Object.values(checks).every((v) => typeof v === "string")) {
    throw new ReadinessError("The API returned unexpected check results.");
  }
  return { status, role, checks: checks as Record<string, string> };
}

export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResult> {
  const signals = [AbortSignal.timeout(REQUEST_TIMEOUT_MS), ...(signal ? [signal] : [])];
  let response: Response;
  try {
    response = await fetch("/readyz", {
      headers: { Accept: "application/json" },
      signal: AbortSignal.any(signals),
    });
  } catch {
    throw new ReadinessError("The API could not be reached.");
  }
  // 503 is a valid answer ("not ready") and carries the same body shape; anything else is a failure.
  if (response.status !== 200 && response.status !== 503) {
    throw new ReadinessError(`The API returned an unexpected status (${String(response.status)}).`);
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ReadinessError("The API returned an unexpected response.");
  }
  const readiness = parseReadiness(body);
  if ((response.status === 200) !== (readiness.status === "ready")) {
    throw new ReadinessError("The API returned an inconsistent readiness response.");
  }
  return { httpStatus: response.status, readiness };
}
