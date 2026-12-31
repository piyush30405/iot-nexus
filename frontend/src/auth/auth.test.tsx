import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import type { Session } from "../api/types";
import { AppRoutes } from "../App";
import { homePath, nextStep } from "./session";

const ORG = "11111111-1111-4111-8111-111111111111";

function session(
  overrides: Partial<Session> = {},
  role = "analyst",
  perms: string[] = ["org.read", "member.read"],
): Session {
  return {
    user: { id: "u1", email: "a@example.test", display_name: "Ada", is_platform_admin: false },
    memberships: [
      {
        organization_id: ORG,
        organization_name: "Acme",
        organization_status: "active",
        role,
        permissions: perms,
      },
    ],
    mfa: { required: false, enrolled: false, verified: false },
    csrf_token: "t",
    idle_expires_at: "2027-01-01T00:00:00Z",
    absolute_expires_at: "2027-01-01T00:00:00Z",
    reauth_valid_until: null,
    ...overrides,
  };
}

type Handler = (url: string, init?: RequestInit) => { status: number; body?: unknown };

function serve(handler: Handler) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const r = handler(url, init);
      return Promise.resolve(
        new Response(r.body === undefined ? null : JSON.stringify(r.body), { status: r.status }),
      );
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

describe("session state machine (P2-1, I-4)", () => {
  it("grants nothing until MFA is complete", () => {
    expect(nextStep(null)).toBe("login");
    expect(nextStep(session({ mfa: { required: true, enrolled: false, verified: false } }))).toBe(
      "mfa-setup",
    );
    expect(nextStep(session({ mfa: { required: true, enrolled: true, verified: false } }))).toBe(
      "mfa-verify",
    );
    expect(nextStep(session({ mfa: { required: false, enrolled: true, verified: false } }))).toBe(
      "mfa-verify",
    );
    expect(nextStep(session({ mfa: { required: true, enrolled: true, verified: true } }))).toBe("ready");
    expect(homePath(session())).toBe(`/orgs/${ORG}`);
    expect(homePath(session({ memberships: [] }))).toBe("/account");
  });
});

describe("sign-in flow", () => {
  it("routes an enrolled admin to the MFA step after the password, and shows generic errors", async () => {
    let signedIn = false;
    const admin = session({ mfa: { required: true, enrolled: true, verified: false } }, "org_admin");
    serve((url, init) => {
      if (url.endsWith("/auth/session"))
        return signedIn ? { status: 200, body: admin } : { status: 401, body: {} };
      if (url.endsWith("/auth/login")) {
        const body = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as { password: string };
        if (body.password !== "right password!") {
          return {
            status: 401,
            body: { error: { code: "invalid_credentials", message: "Invalid e-mail or password." } },
          };
        }
        signedIn = true;
        return { status: 200, body: admin };
      }
      return { status: 404, body: {} };
    });
    renderAt("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("E-mail"), "a@example.test");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid e-mail or password.");
    const results = await axe.run(document.body);
    expect(results.violations).toEqual([]);
    await user.clear(screen.getByLabelText("Password"));
    await user.type(screen.getByLabelText("Password"), "right password!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Verify it’s you" })).toBeInTheDocument();
  });

  it("never renders org pages for a session whose MFA is pending", async () => {
    serve((url) =>
      url.endsWith("/auth/session")
        ? {
            status: 200,
            body: session({ mfa: { required: true, enrolled: false, verified: false } }, "org_admin"),
          }
        : { status: 500, body: {} },
    );
    renderAt(`/orgs/${ORG}/members`);
    expect(
      await screen.findByRole("heading", { name: "Multi-factor authentication required" }),
    ).toBeInTheDocument();
  });
});

describe("members page", () => {
  it("shows role controls only to members who may change roles (the server still decides)", async () => {
    const members = {
      items: [
        {
          membership_id: "m1",
          user_id: "u1",
          email: "a@example.test",
          display_name: "Ada",
          role: "analyst",
          status: "active",
          created_at: "2026-12-31T00:00:00Z",
          version: 1,
        },
        {
          membership_id: "m2",
          user_id: "u2",
          email: "b@example.test",
          display_name: "Bob",
          role: "engineer",
          status: "active",
          created_at: "2026-12-31T00:00:00Z",
          version: 1,
        },
      ],
      next_cursor: null,
    };
    serve((url) =>
      url.endsWith("/auth/session") ? { status: 200, body: session() } : { status: 200, body: members },
    );
    renderAt(`/orgs/${ORG}/members`);
    expect(await screen.findByRole("cell", { name: "Bob" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Role of Bob" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Audit log" })).not.toBeInTheDocument();
    const results = await axe.run(document.body);
    expect(results.violations).toEqual([]);
  });

  it("lets an admin change other members' roles but not their own", async () => {
    const all = [
      "org.read",
      "member.read",
      "member.update_role",
      "member.deactivate",
      "member.invite",
      "audit.read",
    ];
    const members = {
      items: [
        {
          membership_id: "m1",
          user_id: "u1",
          email: "a@example.test",
          display_name: "Ada",
          role: "org_admin",
          status: "active",
          created_at: "2026-12-31T00:00:00Z",
          version: 1,
        },
        {
          membership_id: "m2",
          user_id: "u2",
          email: "b@example.test",
          display_name: "Bob",
          role: "engineer",
          status: "active",
          created_at: "2026-12-31T00:00:00Z",
          version: 1,
        },
      ],
      next_cursor: null,
    };
    serve((url) =>
      url.endsWith("/auth/session")
        ? { status: 200, body: session({}, "org_admin", all) }
        : { status: 200, body: members },
    );
    renderAt(`/orgs/${ORG}/members`);
    expect(await screen.findByRole("combobox", { name: "Role of Bob" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Role of Ada" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Audit log" })).toBeInTheDocument();
  });
});

describe("MFA enrolment page", () => {
  it("starts enrolment exactly once, even under StrictMode (each start replaces the pending secret)", async () => {
    const calls: string[] = [];
    serve((url) => {
      if (url.endsWith("/auth/session")) return { status: 200, body: session() };
      if (url.endsWith("/auth/mfa/totp/enroll")) {
        calls.push(url);
        return {
          status: 200,
          body: { secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/x", qr_svg: "<svg/>" },
        };
      }
      return { status: 404, body: {} };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <StrictMode>
        <QueryClientProvider client={client}>
          <MemoryRouter initialEntries={["/mfa/enroll"]}>
            <AppRoutes />
          </MemoryRouter>
        </QueryClientProvider>
      </StrictMode>,
    );
    expect(await screen.findByLabelText("Setup key")).toHaveTextContent("JBSWY3DPEHPK3PXP");
    expect(calls).toHaveLength(1);
  });
});
