import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../../App";
import { isStale, STALE_AFTER_MS } from "./HealthPage";

const READY = { status: "ready", role: "api", checks: { database: "ok", migrations: "at_head" } };
const NOT_READY = { status: "not_ready", role: "api", checks: { database: "unreachable" } };

type Reply = { status: number; body: unknown } | "network-error";

function mockFetch(...replies: Reply[]) {
  const queue = [...replies];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      // The app shell checks the session on every page; these tests run signed out.
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.startsWith("/api/v1/auth/session"))
        return Promise.resolve(
          new Response(JSON.stringify({ error: { code: "not_authenticated" } }), { status: 401 }),
        );
      const reply = queue.length > 1 ? queue.shift() : queue[0];
      if (reply === undefined || reply === "network-error")
        return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve(new Response(JSON.stringify(reply.body), { status: reply.status }));
    }),
  );
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("HealthPage", () => {
  it("shows a loading state, then live readiness with labelled checks", async () => {
    mockFetch({ status: 200, body: READY });
    renderAt("/health");
    expect(screen.getByRole("status")).toHaveTextContent("Loading system health");
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Dependency checks reported by the API" });
    expect(within(table).getByRole("rowheader", { name: "Database" })).toBeInTheDocument();
    expect(within(table).getByText("OK")).toBeInTheDocument();
    expect(within(table).getByText("Up to date")).toBeInTheDocument();
    expect(screen.getByText(/Last checked:/)).toBeInTheDocument();
  });

  it("shows not-ready (HTTP 503) as a degraded status, not as a failure", async () => {
    mockFetch({ status: 503, body: NOT_READY });
    renderAt("/health");
    expect(await screen.findByText("Not ready")).toBeInTheDocument();
    expect(screen.getByText("Unreachable")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows an error with a working retry when the API cannot be reached", async () => {
    mockFetch("network-error", { status: 200, body: READY });
    renderAt("/health");
    expect(await screen.findByRole("alert")).toHaveTextContent("The API could not be reached.");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Ready")).toBeInTheDocument();
  });

  it("never renders an invalid response as a status", async () => {
    mockFetch({ status: 200, body: { status: "ready" } });
    renderAt("/health");
    expect(await screen.findByRole("alert")).toHaveTextContent("unexpected response");
    expect(screen.queryByText("Ready")).not.toBeInTheDocument();
  });

  it("keeps the last data but marks it stale when a refresh fails", async () => {
    mockFetch({ status: 200, body: READY }, "network-error");
    renderAt("/health");
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check now" }));
    expect(await screen.findByText(/may be out of date/)).toHaveTextContent("The latest check failed");
    expect(screen.getByText("Ready")).toBeInTheDocument();
  });

  it("has no detectable accessibility violations", async () => {
    mockFetch({ status: 200, body: READY });
    const { container } = renderAt("/health");
    await screen.findByText("Ready");
    // color-contrast needs real layout and is not computable in jsdom; contrast is set by the design tokens.
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });
});

describe("isStale", () => {
  it("is stale when the last success is too old or the latest refresh failed", () => {
    expect(isStale(0, STALE_AFTER_MS, false)).toBe(false);
    expect(isStale(0, STALE_AFTER_MS + 1, false)).toBe(true);
    expect(isStale(0, 0, true)).toBe(true);
  });
});

describe("AppShell and routing", () => {
  it("has a skip link, primary navigation and a main landmark", async () => {
    mockFetch({ status: 200, body: READY });
    renderAt("/health");
    await screen.findByText("Ready");
    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute("href", "#main");
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(screen.getByRole("link", { name: "System health" })).toHaveAttribute("aria-current", "page");
  });

  it("sends signed-out visitors from / to sign-in (Phase 2 home), keeping health reachable", async () => {
    mockFetch({ status: 200, body: READY });
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Sign in" })).toBeInTheDocument();
    renderAt("/health");
    expect(await screen.findByRole("heading", { level: 1, name: "System health" })).toBeInTheDocument();
  });

  it("shows a not-found page for unknown routes", () => {
    renderAt("/does-not-exist");
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
  });
});
