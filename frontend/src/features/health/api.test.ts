import { describe, expect, it, vi } from "vitest";

import { fetchReadiness, parseReadiness, ReadinessError } from "./api";

const READY = { status: "ready", role: "api", checks: { database: "ok", migrations: "at_head" } };

function respond(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))),
  );
}

describe("parseReadiness", () => {
  it("accepts the documented shape", () => {
    expect(parseReadiness(READY)).toEqual(READY);
  });

  it.each([
    ["non-object", "ready"],
    ["array", [READY]],
    ["unknown status", { ...READY, status: "maybe" }],
    ["missing role", { status: "ready", checks: {} }],
    ["non-string check value", { ...READY, checks: { database: 1 } }],
    ["checks not an object", { ...READY, checks: ["ok"] }],
  ])("rejects %s", (_name, body) => {
    expect(() => parseReadiness(body)).toThrow(ReadinessError);
  });
});

describe("fetchReadiness", () => {
  it("returns ready on 200", async () => {
    respond(200, READY);
    await expect(fetchReadiness()).resolves.toEqual({ httpStatus: 200, readiness: READY });
    expect(fetch).toHaveBeenCalledWith(
      "/readyz",
      expect.objectContaining({ headers: { Accept: "application/json" } }),
    );
  });

  it("treats 503 with a not_ready body as a valid answer", async () => {
    const body = { status: "not_ready", role: "api", checks: { database: "unreachable" } };
    respond(503, body);
    await expect(fetchReadiness()).resolves.toEqual({ httpStatus: 503, readiness: body });
  });

  it("fails on unexpected HTTP status without exposing the body", async () => {
    respond(500, { error: { code: "internal_error" } });
    await expect(fetchReadiness()).rejects.toThrow("unexpected status (500)");
  });

  it("fails when status code and body disagree", async () => {
    respond(200, { ...READY, status: "not_ready" });
    await expect(fetchReadiness()).rejects.toThrow("inconsistent");
  });

  it("reports network failures as unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    await expect(fetchReadiness()).rejects.toThrow("could not be reached");
  });

  it("rejects a non-JSON body", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response("<html>", { status: 200 }))),
    );
    await expect(fetchReadiness()).rejects.toThrow(ReadinessError);
  });
});
