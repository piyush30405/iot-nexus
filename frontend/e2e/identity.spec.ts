import { expect, test, type Page } from "@playwright/test";
import { randomBytes } from "node:crypto";

import { axeViolations, mailToken, testPassword, totp } from "./support";

const root = {
  email: process.env["E2E_ROOT_EMAIL"] ?? "",
  password: process.env["E2E_ROOT_PASSWORD"] ?? "",
  totp: process.env["E2E_ROOT_TOTP"] ?? "",
};

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("platform admin bootstraps an org whose invited admin must enrol MFA before access", async ({
  page,
  browser,
}) => {
  // 1. Platform admin: password, then TOTP (I-4: nothing is reachable before MFA).
  await signIn(page, root.email, root.password);
  await expect(page.getByRole("heading", { level: 1, name: "Verify it’s you" })).toBeVisible();
  await page.getByLabel("Verification code").fill(totp(root.totp));
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Platform administration" })).toBeVisible();

  // R-5: hardened cookies work over http://127.0.0.1 in a real browser.
  const cookies = await page.context().cookies();
  const session = cookies.find((c) => c.name === "__Host-iotn_session");
  expect(session).toMatchObject({ secure: true, httpOnly: true, sameSite: "Lax", path: "/" });
  expect(cookies.find((c) => c.name === "__Host-iotn_csrf")).toMatchObject({ secure: true, httpOnly: false });

  // 2. Create an org and invite its first admin.
  const slug = `e2e-${randomBytes(4).toString("hex")}`;
  await page.getByLabel("Name", { exact: true }).fill(`E2E ${slug}`);
  await page.getByLabel("Identifier").fill(slug);
  await page.getByRole("button", { name: "Create organisation" }).click();
  const row = page.getByRole("row", { name: new RegExp(slug) });
  await expect(row).toBeVisible();
  const adminEmail = `e2e-admin-${randomBytes(4).toString("hex")}@example.test`;
  await row.getByLabel("Admin e-mail").fill(adminEmail);
  await row.getByRole("button", { name: "Invite admin" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Administrator invitation sent." })).toBeVisible();
  expect(await axeViolations(page)).toEqual([]);

  // 3. Forged org id in the URL: "not found", never data (FR-IAM-006).
  await page.goto("/orgs/00000000-0000-4000-8000-000000000000");
  await expect(page.getByRole("alert")).toContainText("was not found, or you do not have access");

  // 4. The invited admin accepts from the e-mailed link (fragment token) in a fresh browser context.
  const token = await mailToken(adminEmail);
  const invitee = await (await browser.newContext()).newPage();
  await invitee.goto(`/invite#token=${token}`);
  await expect(invitee.getByRole("heading", { level: 1, name: `Join E2E ${slug}` })).toBeVisible();
  expect(invitee.url()).not.toContain(token); // token removed from the address bar
  await invitee.getByLabel("Your name").fill("E2E Org Admin");
  await invitee.getByLabel(/Choose a password/).fill(testPassword());
  await invitee.getByRole("button", { name: "Create account and join" }).click();

  // 5. MFA enrolment with the invitation's proof (D-29), recovery codes once, then org access.
  await expect(
    invitee.getByRole("heading", { level: 1, name: "Set up multi-factor authentication" }),
  ).toBeVisible();
  const key = (await invitee.getByLabel("Setup key").textContent()) ?? "";
  await invitee.getByLabel("6-digit code from the app").fill(totp(key));
  await invitee.getByRole("button", { name: "Confirm" }).click();
  await expect(invitee.getByRole("heading", { level: 1, name: "Save your recovery codes" })).toBeVisible();
  await expect(invitee.getByRole("main").getByRole("listitem")).toHaveCount(10);
  await invitee.getByLabel(/I have saved these codes/).check();
  await invitee.getByRole("button", { name: "Continue" }).click();
  await expect(invitee.getByRole("heading", { level: 1, name: "Organisation" })).toBeVisible();
  await expect(invitee.getByRole("main").getByText(`E2E ${slug}`, { exact: true })).toBeVisible();
  await invitee.getByRole("link", { name: "Members" }).click();
  await expect(invitee.getByRole("cell", { name: adminEmail })).toBeVisible();
  expect(await axeViolations(invitee)).toEqual([]);
});
