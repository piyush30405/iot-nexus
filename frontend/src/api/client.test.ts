import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, clearFragment, csrfToken, readFragmentToken, toApiError } from "./client";

afterEach(() => {
  document.cookie = "__Host-iotn_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("api client", () => {
  it("sends the CSRF token and If-Match only where needed", async () => {
    const fetchMock = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 })),
    );
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(document, "cookie", "get").mockReturnValue("other=1; __Host-iotn_csrf=tok%3Dabc");
    await api("/api/v1/x", { method: "PATCH", body: { a: 1 }, ifMatch: 3 });
    await api("/api/v1/y");
    const [, patch] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const [, get] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect(patch.headers).toMatchObject({ "X-CSRF-Token": "tok=abc", "If-Match": '"3"' });
    expect(patch.credentials).toBe("same-origin");
    expect(get.headers).not.toHaveProperty("X-CSRF-Token");
  });

  it("maps the error envelope to stable codes, details and Retry-After", async () => {
    const body = {
      error: { code: "login_locked", message: "Too many", details: [{ field: "p", issue: "x" }, 5] },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify(body), { status: 429, headers: { "Retry-After": "12" } }),
        ),
      ),
    );
    const error = (await api("/api/v1/z").catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect([error.status, error.code, error.retryAfterS, error.details]).toEqual([
      429,
      "login_locked",
      12,
      [{ field: "p", issue: "x" }],
    ]);
    expect(toApiError(500, "garbage", null).code).toBe("unexpected_response");
  });

  it("reports network failures and handles 204", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("down"))),
    );
    await expect(api("/api/v1/z")).rejects.toMatchObject({ code: "network_error", status: 0 });
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(null, { status: 204 }))),
    );
    await expect(api("/api/v1/z", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("reads one-time tokens from the fragment purely, and clears them separately", () => {
    const token = "A".repeat(43);
    window.history.replaceState(null, "", `/invite#token=${token}`);
    expect(readFragmentToken()).toBe(token);
    expect(readFragmentToken()).toBe(token); // pure: a second call (StrictMode) still sees it
    clearFragment();
    expect(window.location.hash).toBe("");
    expect(readFragmentToken("#token=short")).toBeUndefined();
    expect(csrfToken("a=1")).toBeUndefined();
  });
});
