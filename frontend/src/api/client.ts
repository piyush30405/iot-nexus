import { useEffect, useState } from "react";

/** Typed client for `/api/v1` (API_SPEC). Same-origin cookies carry the session (ADR-0006); unsafe methods
 * echo the session-bound CSRF token from the readable `__Host-iotn_csrf` cookie. Errors become `ApiError`
 * with the stable error code, so views branch on codes, never on message text. */

export const REQUEST_TIMEOUT_MS = 10_000;
const CSRF_COOKIE = "__Host-iotn_csrf";
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export interface ErrorDetail {
  field: string;
  issue: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: readonly ErrorDetail[] = [],
    readonly retryAfterS?: number,
  ) {
    super(message);
  }
}

export function csrfToken(cookie: string = document.cookie): string | undefined {
  for (const part of cookie.split(";")) {
    const [name, ...rest] = part.trim().split("=");
    if (name === CSRF_COOKIE) return decodeURIComponent(rest.join("="));
  }
  return undefined;
}

interface Options {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  ifMatch?: number;
  signal?: AbortSignal;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function toApiError(status: number, body: unknown, retryAfter: string | null): ApiError {
  const error = isRecord(body) && isRecord(body["error"]) ? body["error"] : undefined;
  const code = typeof error?.["code"] === "string" ? error["code"] : "unexpected_response";
  const message = typeof error?.["message"] === "string" ? error["message"] : "The request failed.";
  const raw = Array.isArray(error?.["details"]) ? (error["details"] as unknown[]) : [];
  const details = raw.filter(
    (d): d is ErrorDetail => isRecord(d) && typeof d["field"] === "string" && typeof d["issue"] === "string",
  );
  const retry = retryAfter === null ? undefined : Number(retryAfter);
  return new ApiError(status, code, message, details, Number.isFinite(retry) ? retry : undefined);
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (UNSAFE.has(method)) {
    const token = csrfToken();
    if (token) headers["X-CSRF-Token"] = token;
  }
  if (options.ifMatch !== undefined) headers["If-Match"] = `"${String(options.ifMatch)}"`;
  const signals = [AbortSignal.timeout(REQUEST_TIMEOUT_MS), ...(options.signal ? [options.signal] : [])];
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? null : JSON.stringify(options.body),
      signal: AbortSignal.any(signals),
    });
  } catch {
    throw new ApiError(0, "network_error", "The server could not be reached. Check your connection.");
  }
  if (response.status === 204) return undefined as T;
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    if (response.ok)
      throw new ApiError(response.status, "unexpected_response", "Unexpected server response.");
  }
  if (!response.ok) throw toApiError(response.status, body, response.headers.get("Retry-After"));
  return body as T;
}

/** Reads a one-time token from the URL fragment (e-mailed links use `#token=…` so it never reaches server
 * logs). Pure, so it is safe in a React state initializer (StrictMode may call that twice). */
export function readFragmentToken(hash: string = window.location.hash): string | undefined {
  const match = /(?:^#|&)token=([A-Za-z0-9_-]{43})(?:&|$)/.exec(hash);
  return match?.[1];
}

/** Removes the fragment (and so the token) from the address bar and history; call once from an effect. */
export function clearFragment(): void {
  if (window.location.hash)
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
}

/** The token from the fragment, read once per mount; the address bar is cleared after mounting. */
export function useFragmentToken(): string | undefined {
  const [token] = useState(() => readFragmentToken());
  useEffect(clearFragment, []);
  return token;
}
