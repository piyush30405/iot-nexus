# Phase 2 plan: identity, tenancy and admin MFA

- **Status:** **Approved by the user on 2026-12-31.** S-1…S-6 and A-1/A-2 are approved, with mandatory conditions P2-1…P2-12 (DECISION_LOG D-27…D-34). Implementation is authorised, starting with WP2.0.
- **Date:** 2026-12-31
- **Branch:** `phase-2/identity-tenancy-mfa`, cut from `main` at `e362556` (tag `phase-1-complete`).
- **Authorised by:** the user on 2026-12-31: "I authorize the start of IoT Nexus Phase 2". First step: architecture review and plan only.
- **Inputs:** SRS (FR-IAM-001…009, FR-ORG-001…005, NFR-SEC-001/003/004/005), PRP, ADR-0005, ADR-0006 (C-6.1), ADR-0014 (C-14.1–14.4), ADR-0015 (C-15.1/15.2), AUTHZ_MODEL, THREAT_MODEL (TH-01…05, TH-17…21, TH-24), DATA_MODEL §3.1/§5, API_SPEC, TEST_STRATEGY (T-IAM-*, T-ORG-*), ROADMAP Phase 2, DECISION_LOG (I-1…I-4, SO-1…SO-5), and the Phase 1 code on `main`.

## 1. Scope
**In scope** (ROADMAP Phase 2):
- users, sessions and throttling;
- organisations, memberships, the four fixed roles, and invitations;
- RLS roles and policies;
- the audit writer;
- the platform CLI;
- admin TOTP MFA (C-6.1);
- the login and org-switch UI shell.

**Out of scope** (ADR-0006, unchanged):
- SSO/OIDC, WebAuthn, self-service password reset by email, "remember me";
- MFA enforcement for non-admin roles (RR-01);
- custom roles (ADR-0014);
- devices and everything from Phase 3 onwards.

**Exit evidence** (ROADMAP): T-IAM-001…017 and T-ORG-001…005 green, including the generated cross-tenant suite. T-IAM-014 (workers) is listed for Phase 4. Phase 2 ships only the handler harness for it.

## 2. Review findings
Each finding is a gap or conflict between the approved documents and what Phase 2 needs, or between the documents and the Phase 1 code. None of them requires changing an approved decision. The security-relevant ones become decisions in §4.

| # | Finding | Effect | Resolution |
|---|---|---|---|
| F-1 | `memberships` has RLS `org_isolation`. `GET /auth/session` must list a user's memberships across all orgs, and the MFA rule (AUTHZ §2.3) needs "is `org_admin` in **any** org". Neither query is possible under RLS without an org context | design gap | S-1 |
| F-2 | `audit_events.organization_id` is nullable for platform and authentication events, but the `org_isolation` `WITH CHECK` rejects a NULL org. So `auth.login_failed` and the `platform.*` events cannot be written by `iotn_app` | design gap | S-2 |
| F-3 | MFA-required users who have not enrolled yet enrol from a password-only session. Someone who knows only the password of a newly promoted admin could enrol **their own** authenticator first and take over the admin account | **security gap** | S-3 |
| F-4 | ADR-0006 allows "admin-initiated reset only" but does not say which admin. A user can belong to several orgs, so an org admin resetting a global account's password or MFA would let one tenant's admin take over a user's access to other tenants | **security gap** | S-4 |
| F-5 | Re-authentication is required for disabling MFA (C-6.1) but its window and factors are undefined. Password change and recovery-code regeneration need the same rule | spec gap | S-5 |
| F-6 | Migration `0001` sets default privileges: `iotn_platform` gets `SELECT` on **every** future table, and `iotn_app` gets `UPDATE, DELETE` on every future table. Applied as-is, the platform pool could read password hashes, session hashes and TOTP ciphertext, and the app role could alter the audit log (contradicts DATA_MODEL §5 and TH-20) | **Phase 1 code vs design** | fixed in migrations 0002–0005 with explicit `REVOKE` plus column-level grants, and asserted by a new catalogue test (§6). This tightens security; no approval needed |
| F-7 | AES-GCM for TOTP seeds (C-6.1) is not in the Python standard library. Argon2id needs `argon2-cffi`. The QR code shown at enrolment needs an encoder | new dependencies | S-6 |
| F-8 | API_SPEC has no MFA, re-authentication or membership-removal endpoints. AUTHZ §2.2 only says "MFA enrolment/verification/recovery-code endpoints (Phase 2)" | spec gap | §5.3. These are additive API_SPEC changes, made after this review |
| F-9 | `config.DbRole` only knows `app` and `owner`. There is no platform pool, no `IOTN_DATA_KEY`, no `IOTN_REQUIRE_ADMIN_MFA`, and no trusted-proxy setting | Phase 1 code | WP2.0 |
| F-10 | The per-IP throttle keys on the client IP. Trusting `X-Forwarded-For` by default would let an attacker rotate the IP and bypass that limit | design detail | Default: socket peer only. `IOTN_TRUSTED_PROXY_CIDRS` (empty by default) opts in to forwarded headers. Routine |
| F-11 | Invitation e-mails need delivery, but the outbox runner arrives only in Phase 4 (ADR-0003). Showing the invite link to the inviting admin would break e-mail binding: the admin could create the account and pick its password | design gap | A-1 |
| F-12 | Platform suspension of an org (`platform.org.suspend`) has no defined effect on members | spec gap | A-2 |
| F-13 | A plain double-submit CSRF token is not bound to the session (cookie-tossing from a sibling subdomain can plant both values) | hardening | session-bound token: `HMAC(IOTN_SESSION_KEY, session_id)`, plus the existing Origin check. Tightening only; routine |
| F-14 | There is no `contracts/openapi/v1.json` yet, although API_SPEC says it is committed and diffed in CI | Phase 1 gap | WP2.9 adds the snapshot and the CI diff |

## 3. Proposed architecture

### 3.1 Modules (ENGINEERING_STANDARDS §1–2)
| Module | Owns | Notes |
|---|---|---|
| `identity` | `users`, `user_sessions`, `auth_throttle`, `user_mfa_totp`, `user_recovery_codes`; password hashing, sessions, CSRF, throttle, TOTP, re-authentication, `Authenticator` seam | only module that touches credential tables |
| `orgs` | `organizations`, `memberships`, `invitations`; `policy.py` (the **only** place roles appear, ADR-0014); `TenantContext` resolution | escalation rules expressed on permission sets |
| `audit` | `audit_events`; `AuditWriter` (transactional for successful actions; own short transaction for failures) | append-only |
| `ops.platform` | the platform pool (`iotn_platform`), platform org list/create/suspend, admin invitations, CLI bootstrap | import-linter: nothing else may import the platform engine (T-ENG-001) |
| `api` | routers, dependencies (`current_session`, `require_mfa_complete`, `tenant_context`), cookie/CSRF middleware, error mapping | thin: parse → one service call → map errors |
| `db` | engines per role, `tenant_transaction(ctx)` (sets `app.org_id` with `set_config(..., true)` in `after_begin`), RLS catalogue | no session-level `SET` anywhere (lint, T-IAM-013) |

New import-linter contracts:
- `identity`, `orgs` and `audit` do not import `api`;
- only `ops.platform` imports the platform engine factory;
- no module outside `orgs` imports `orgs.policy` internals other than `require`/`Permission`.

### 3.2 Request pipeline (tenant route)
1. Middleware: request id. Origin check and CSRF check on unsafe methods.
2. `current_session`:
   - SHA-256 of the cookie token → `user_sessions` lookup;
   - idle and absolute expiry check;
   - `last_seen_at` updated at most once per minute, and the idle expiry slides with it.
3. `require_mfa_complete`:
   - if the user is MFA-required (platform admin, or `org_admin` anywhere; computed **per request** through S-1) and the session has no `mfa_verified_at`, every non-§2.2 route returns **403 `mfa_required`** (I-4: the whole session);
   - an unenrolled MFA-required user gets **403 `mfa_enrollment_required`**.
4. `tenant_context(org_id)`:
   - membership is resolved server-side for (session user, path `org_id`) through S-1;
   - no active membership → **404 `resource_not_found`** (FR-IAM-004/006);
   - suspended org → A-2;
   - builds `TenantContext(org_id, user_id, permissions)`; the context carries the permission set, not the role (C-14.4).
5. Router → service. The service calls `policy.require(ctx, Permission.X)`. A missing permission → **403 `permission_denied`**; the resource exists in the caller's org, so a 403 discloses nothing.
6. The repository runs inside `tenant_transaction(ctx)`. The `after_begin` hook calls `set_config('app.org_id', ctx.org_id, true)`, and RLS plus explicit `organization_id` filters apply. Audit rows are written in the same transaction.

### 3.3 Session lifecycle (ADR-0006; FR-IAM-007)
| Event | Effect |
|---|---|
| Login with the correct password | **new** session row and token (no fixation). For an MFA-required user the state is `mfa_pending` (`mfa_verified_at` NULL) |
| TOTP or recovery code verified | the session is **rotated** (new token, old row deleted) and `mfa_verified_at` is set |
| Each request | idle 30 min sliding, absolute 12 h. On expiry → 401 `session_expired` and the row is deleted |
| Re-authentication (S-5) | sets `reauth_at`; sensitive actions need `now − reauth_at ≤ 10 min` |
| Logout | row deleted; cookies cleared |
| Password change, global deactivation, membership deactivation or removal, MFA replaced or reset, admin credential reset (S-4) | **all** of that user's sessions are revoked (except the current one for a self-service password change, which is rotated) |
| Became `org_admin` mid-session | next request → `mfa_required` or `mfa_enrollment_required` (AUTHZ §2.3) |

- **Cookies:**
  - session: `__Host-iotn_session` (`HttpOnly; Secure; SameSite=Lax; Path=/`);
  - CSRF: `iotn_csrf`, which JS can read, echoed in `X-CSRF-Token` (F-13).
- **Expired rows:** deleted on lookup and by a housekeeping task that holds an advisory lock. This is an approved hard delete of expired ephemeral data (DATA_MODEL §1). `ip` and `user_agent` are kept for at most the session's lifetime plus 7 days.

### 3.4 Authentication abuse controls (ADR-0015 C-15.1, fail closed)
- **Shared throttle:** `auth_throttle` with one atomic `INSERT … ON CONFLICT … RETURNING` per attempt. It runs in its own transaction **before** any verification. Keys:
  - login: `email:<normalised>` and `ip:<ip>`;
  - MFA: `mfa:<user_id>`;
  - invitations: `invite:<token_hash>` and `ip:<ip>`;
  - re-authentication: `reauth:<user_id>`.
- **Policy:** 5 failures → progressive delay; 10 → 15-minute lock; 429 `login_locked`. If the store is unavailable → 503 and verification never runs.
- **No account enumeration:**
  - unknown e-mails run a dummy Argon2id verify to equalise timing;
  - every failure returns the same generic message;
  - invitation preview errors are uniform.
- **Argon2id:** m = 19 MiB, t = 2, p = 1; rehash on login when the parameters change. The cheaper test-only parameters are allowed **only** with `IOTN_ENV=test`, and the API refuses them in `prod`.
- **Password rules:** minimum 12 characters; checked against a bundled common-password list (S-6); maximum 256 characters to bound hashing cost.

### 3.5 Organisations, invitations and account lifecycle
**Bootstrap.** `iotnexus admin create-platform-admin --email` prompts for the password on the TTY and enrols TOTP in the terminal. It prints the secret and otpauth URI once, with a LOCAL DEMO ONLY note when `env=local`. No default credentials exist (TH-24).

**Organisation creation.** A platform admin calls `POST /platform/orgs` through the platform pool, then `POST /platform/orgs/{id}/admin-invitations`. The org admin's invitation is accepted like any other.

**Invitations:**
- 32-byte token, stored as SHA-256; bound to an e-mail and a role; valid 72 h; single use; revocable;
- partial unique index: one open invitation per (org, e-mail);
- the inviter can only grant a permission set that is a subset of their own (AUTHZ §4.2).

**Accept:**
- **new e-mail:** create the user with a password. If the role is `org_admin`, the TOTP enrolment completes in the same flow before the membership becomes active. The invitation token is the e-mail-possession proof (S-3).
- **existing user:** the caller must be logged in as the user with that e-mail. Otherwise the endpoint answers "sign in to accept". The token alone never attaches a membership to an existing account.

**Membership:**
- role change (`member.update_role`) and deactivation (`member.deactivate`) are checked by the escalation rules AUTHZ §4.1–4.7 on permission sets;
- the last holder of `member.update_role` is protected (409 `last_admin`);
- no self-promotion; stepping down is allowed only if another admin remains;
- removal is deactivation (soft lifecycle) and revokes the user's sessions.

**Global account lifecycle:**
- deactivation, password reset and MFA reset are platform-level actions (S-4);
- `is_platform_admin` is never settable through the API (AUTHZ §3).

### 3.6 Admin MFA (C-6.1, I-4)
- **TOTP:** RFC 6238 (SHA-1, 6 digits, 30 s, ±1 step), stdlib `hmac`, tested against the RFC test vectors. **Replay protection:** `last_used_step` per user, and a code at or below it is rejected.
- **Seed storage:**
  - 20 random bytes, encrypted with AES-256-GCM under `IOTN_DATA_KEY`;
  - stored as `key_id ‖ nonce ‖ ciphertext`, so keys can rotate;
  - AAD = `user_id`, so a ciphertext cannot be swapped between users;
  - never logged and never returned after enrolment.
- **Recovery codes:** 10 codes, each 16 base32 characters (80 bits), shown once, stored as HMAC-SHA-256 under `IOTN_DATA_KEY`, single use. Using one is audited and reported in the UI ("n codes left").
- **Enrolment:** start (needs S-3 proof) → the user scans the QR / enters the text secret → confirm with a valid code → MFA enabled and recovery codes shown once.
- **MFA-required users:**
  - cannot disable MFA, only **replace** it (S-5 re-authentication + current TOTP, or a CLI reset per S-4);
  - other users may enrol voluntarily and disable with re-authentication;
  - all of these actions are audited.
- **Production guard:** with `IOTN_ENV=prod`, the API refuses to start if `IOTN_REQUIRE_ADMIN_MFA` is false or `IOTN_DATA_KEY` is missing or weak. Defaults are true in local and test.

### 3.7 Row-level security and tenant isolation
| Table | RLS | `iotn_app` grants | `iotn_platform` grants |
|---|---|---|---|
| `organizations` | policy `id = iotn_current_org()` | SELECT, UPDATE(name, settings) | SELECT, INSERT, UPDATE(status) |
| `memberships` | `org_isolation` | SELECT, INSERT, UPDATE(role, status) | SELECT(id, organization_id, user_id, role, status) |
| `invitations` | `org_isolation` | SELECT, INSERT, UPDATE(revoked_at, accepted_at) | SELECT, INSERT (admin invitations) |
| `audit_events` | `org_isolation` + S-2 insert-only NULL-org policy | **INSERT, SELECT only** | SELECT (incl. NULL-org rows) |
| `users` | none (global) | SELECT, INSERT, UPDATE | SELECT(id, email, display_name, status, is_platform_admin) only |
| `user_sessions`, `auth_throttle`, `user_mfa_totp`, `user_recovery_codes` | none (global; identity module only) | DML as needed | **none** |

- All org-scoped tables use `ENABLE` + `FORCE` RLS, have `organization_id NOT NULL` (except `audit_events`), and `UNIQUE (organization_id, id)` with composite FKs for children (ADR-0005 layer 2).
- **`SECURITY DEFINER` helpers:**
  - all have a fixed `search_path = pg_catalog, public`, `REVOKE ALL FROM PUBLIC`, and `EXECUTE` for `iotn_app` only;
  - they return the minimum columns needed;
  - list: S-1's `iotn_user_memberships(user_id)` and `iotn_membership_for(user_id, org_id)`, plus `iotn_invitation_by_token_hash(hash)` (DATA_MODEL §3.1).
- The pool keeps `reset_on_return='rollback'`. No autocommit on tenant pools.

### 3.8 Cross-tenant attack prevention (TH-04, TH-05, TH-17)
| Attack | Control | Test |
|---|---|---|
| Forged `org_id` in the URL | membership resolved server-side; 404 | T-IAM-004 |
| IDOR: other org's membership or invitation id under own `org_id` | repository `organization_id` filter + RLS; 404 | T-IAM-005-* (generated) |
| Missed filter | RLS makes it "no rows" | T-IAM-012, T-IAM-003 |
| Context leak across pooled connections | transaction-local `set_config`; rollback on return | T-IAM-013 |
| Invitation token reuse, cross-org accept, or wrong e-mail | single use, e-mail binding, hashed lookup | T-ORG-003 |
| Escalation through role change or invitation | permission-subset rule, last-admin, no self-promotion, no platform flag via API | T-ORG-004 |
| Platform admin reading tenant data | no implicit access (D-8); the platform pool has column-limited grants (F-6) | T-IAM-005-*, new grants test |
| Definer-function abuse | minimal return columns; caller must already hold a verified session; inputs typed `uuid` / `bytea` | unit tests on the functions |
| CSRF / cross-origin | SameSite + session-bound token + Origin allowlist | T-IAM-011 |

## 4. Decisions needing your approval (security-critical)
| Id | Question | Options | Recommendation |
|---|---|---|---|
| **S-1** | How do the session and MFA rule read a user's memberships across orgs (F-1)? | (a) narrow `SECURITY DEFINER` functions returning (org id, org name, org status, role, membership status) for one user; (b) a second permissive RLS policy `user_id = app.user_id` on `memberships` and `organizations` | **(a).** Same pattern ADR-0005 already uses for device and invitation lookups. It keeps `org_isolation` as the only read policy; (b) adds a second GUC that every future policy review must reason about |
| **S-2** | Where do org-less audit events go (F-2)? | (a) on `audit_events`, an extra RLS policy `FOR INSERT TO iotn_app WITH CHECK (organization_id IS NULL)`; NULL-org rows readable only through the platform pool; (b) a separate global `security_events` table | **(a).** One append-only audit table. Tenants never see NULL-org rows; the app role can add them but never read, update or delete them |
| **S-3** | What proves identity for first-time MFA enrolment of an MFA-required user (F-3)? | (a) password session only; (b) invitation token (new admins) or a one-time **enrolment link e-mailed** to the account address, 30 min, single use (promoted existing users); CLI for the first platform admin; (c) only a platform admin can enrol other users | **(b).** It closes the password-only takeover window, and its cost is one e-mail. Until enrolled, a promoted user's session grants **nothing** (stricter than today's text, consistent with I-4) |
| **S-4** | Who can reset a global account's password, MFA or status (F-4)? | (a) any org admin of an org the user belongs to; (b) an org admin, only when the user belongs to no other org; (c) **platform admin via CLI only** (`iotnexus admin reset-password|reset-mfa|deactivate-user`), audited, revoking all sessions, delivering a one-time reset link by e-mail | **(c)** for release 1. Org admins can still deactivate the *membership* in their org |
| **S-5** | Re-authentication for sensitive self-service actions (F-5)? | window 5 / **10** / 15 min; factors: password, + TOTP for MFA-enabled users | **10 min, password + current TOTP when MFA is enabled.** Required for: password change, MFA replace or disable, recovery-code regeneration |
| **S-6** | New dependencies (F-7) | `argon2-cffi` (MIT; named in ADR-0006); `cryptography` (Apache-2.0/BSD, PyCA; AES-GCM, also needed by ADR-0013 webhook secrets); `segno` (BSD-3, pure Python, no dependencies; server-side QR as SVG); a common-password list from a permissively licensed source, bundled as data (no network fetch) | **Approve all four.** Alternative for the QR: text-only secret entry (no `segno`), at a usability cost |

**Lower-consequence architecture choices** (I'll proceed with the recommendation unless you object):
| Id | Choice | Recommendation |
|---|---|---|
| A-1 | Invitation and enrolment e-mail delivery before the Phase 4 outbox (F-11) | Synchronous SMTP to Mailpit after commit, 5 s timeout. `delivery_status` is stored on the invitation; on failure the admin re-sends, which issues a new token. The link is never shown to the inviter. Moves to the outbox in Phase 4 |
| A-2 | Effect of org suspension (F-12) | Members get **403 `org_suspended`** on every tenant route of that org (they are members, so this discloses nothing). Sessions stay valid for their other orgs. Platform admins can reactivate |

## 5. Dependencies, migrations, API contracts and frontend

### 5.1 Dependencies
| Type | Item | Status |
|---|---|---|
| Runtime (Python) | `argon2-cffi`, `cryptography`, `segno` | needs approval (S-6) |
| Data | common-password list (≈ 100 k entries, permissive licence, checksum recorded) | needs approval (S-6) |
| Frontend | none new (React Router, TanStack Query already present) | — |
| Infra | `IOTN_DATA_KEY`, `IOTN_SESSION_KEY` generated by `init-secrets`; `IOTN_DB_PLATFORM_PASSWORD` wired into `Settings`; Mailpit already in Compose | routine |

### 5.2 Migrations (Alembic, run as `iotn_owner`; each reversible on an empty test DB)
| Rev | Content |
|---|---|
| 0002 identity | `users` (citext e-mail, unique), `user_sessions` (token_hash unique, mfa_verified_at, reauth_at, idle/absolute expiry), `auth_throttle`. Plus the grant hardening from F-6: revoke platform access on credential tables; column grants |
| 0003 tenancy | `organizations`, `memberships`, `invitations`; RLS `ENABLE` + `FORCE` + policies; composite keys; S-1 and invitation definer functions |
| 0004 mfa | `user_mfa_totp` (user_id PK, secret_enc, key_id, enabled_at, last_used_step), `user_recovery_codes` (user_id, code_hmac, used_at), `mfa_enrollment_tokens` (S-3) |
| 0005 audit | `audit_events` + indexes; `iotn_app` INSERT/SELECT only; S-2 insert policy |

### 5.3 API additions (additive to API_SPEC; OpenAPI snapshot committed)
- **Already listed in API_SPEC:**
  - `POST /auth/login`, `POST /auth/logout`, `GET /auth/session`, `POST /auth/password`;
  - `GET /invitations/{token}`, `POST /invitations/{token}/accept`;
  - org, members and invitations routes;
  - `GET /orgs/{org_id}/audit-events`;
  - `/platform/orgs*`.
- **New (self-service, AUTHZ §2.2):**
  - `POST /auth/mfa/verify` (TOTP or recovery code);
  - `POST /auth/reauth`;
  - `GET /auth/mfa`;
  - `POST /auth/mfa/totp/enroll` (start);
  - `POST /auth/mfa/totp/confirm`;
  - `POST /auth/mfa/totp/replace`;
  - `DELETE /auth/mfa` (non-required users only);
  - `POST /auth/mfa/recovery-codes`;
  - `GET /auth/mfa/enrollment/{token}` (S-3).
- **New error codes:** `mfa_required`, `mfa_enrollment_required`, `reauth_required`, `org_suspended`.
- `POST /orgs/{org_id}/invitations/{id}/resend` (A-1) needs `member.invite`.
- The permission catalogue is unchanged.

### 5.4 Frontend (shell; ENGINEERING_STANDARDS §3; five data states everywhere)
- **Pages:** login → MFA verify → enrolment (QR + text, recovery codes shown once with an "I saved these" confirmation); the session bootstrap via `GET /auth/session`, with the `org_id` in the URL; the org switcher.
- **Org pages:** profile (read / edit by permission), members (role change and deactivate, with last-admin errors surfaced), invitations (create / revoke / resend), audit log (`audit.read`).
- **Other pages:** invitation accept (new or existing user), account (password change, MFA status and replace, re-authentication dialog), platform admin (org list, create, suspend, admin invite).
- **Fetch wrapper:**
  - sends `X-CSRF-Token`;
  - handles 401 → login, 403 `mfa_*` → MFA flow;
  - shows 404 as "not found" (never "forbidden");
  - shows 429 with `Retry-After`.
- **UI permissions:** derived from the permission set returned by the API. They only hide controls; the server always decides.
- **Accessibility:** axe on every new page, keyboard path for login and MFA, and status never shown by colour alone.

## 6. Test plan
- **Unit:**
  - TOTP against RFC 6238 vectors, step window and replay;
  - AES-GCM round trip, tamper and AAD-swap rejection;
  - recovery-code single use;
  - password policy; Argon2 rehash;
  - permission map = AUTHZ §2.1 (T-IAM-017, parsed from the doc);
  - escalation rules on permission sets (T-ORG-004);
  - AST lint: no role-name comparisons outside `orgs/policy.py`; no session-level `SET app.`.
- **Integration (real PostgreSQL):**
  - T-IAM-001 route inventory (401 without a session) and T-IAM-010 (every route declares a permission or is listed in AUTHZ §2.2/§2.4);
  - T-IAM-003 / T-IAM-012 catalogue;
  - **new grants test:** the platform role cannot select credential tables and the app role cannot UPDATE/DELETE `audit_events` (F-6);
  - T-IAM-004/005-*/006 generated cross-tenant suite: every tenant route × {other org's id, own org + other org's resource id} → 404, with ≥ 2 orgs per test;
  - T-IAM-007 session lifecycle, using an injected `Clock`;
  - T-IAM-008 / T-ORG-005 audit coverage;
  - T-IAM-009 throttle;
  - T-IAM-011 CSRF/Origin;
  - **T-IAM-013** pooling (pool size 2, interleaved orgs, rollback);
  - **T-IAM-015** MFA, including S-3 / S-5;
  - **T-IAM-016** two app instances with separate engines against one DB: 50-way parallel burst, cross-instance lock, throttle store down → 503;
  - T-ORG-001…005;
  - definer-function tests (minimal columns, `EXECUTE` grants, fixed `search_path`);
  - log-capture test: no passwords, tokens, TOTP seeds or recovery codes in logs (T-OPS-003).
- **E2E (Playwright, against the real stack):**
  - platform-admin bootstrap → org creation → admin invite via Mailpit → accept with MFA enrolment → member invite → role change → cross-org URL tampering shows "not found";
  - `__Host-` + `Secure` cookies over `http://localhost` verified in Chromium (ADR-0006 open point).
- **Regression:** all Phase 1 tests stay green (health/readiness, guards, vuln gate, MX-1 tooling, frontend health page).
- **Isolation (I-1):** the harness refuses to run unless `IOTN_ENV=test` and the DB is `iotn_test_*`; tests create synthetic orgs and users only.

New test ids are assigned in TEST_STRATEGY once this plan is approved.

## 7. Implementation order (work packages; each ends green on lint, mypy, unit and integration before the next)
| WP | Content | Depends on |
|---|---|---|
| 2.0 | Settings (platform role, keys, MFA flag, proxies, prod guards); approved dependencies; `Clock`; domain errors; `tenant_transaction`; import-linter contracts; grants catalogue test (fails first) | S-6 |
| 2.1 | Migrations 0002–0005 + RLS / grant / definer tests (T-IAM-003/012/013) | 2.0, S-1, S-2 |
| 2.2 | `identity`: hashing, throttle (T-IAM-009/016), sessions and cookies (T-IAM-007), CSRF (T-IAM-011), login/logout/session/password, `AuditWriter` | 2.1 |
| 2.3 | MFA: TOTP, encryption, enrolment (S-3), verify, recovery codes, re-auth (S-5), prod guard (T-IAM-015); CLI `create-platform-admin` | 2.2 |
| 2.4 | `orgs`: `policy.py` (T-IAM-017), `TenantContext` dependency, org and member endpoints, escalation rules (T-ORG-001/002/004) | 2.1, 2.2 |
| 2.5 | Invitations: create/list/revoke/resend, preview/accept, SMTP to Mailpit (A-1) (T-ORG-003) | 2.3, 2.4 |
| 2.6 | `ops.platform`: org create/list/suspend (A-2), admin invitations; CLI reset/deactivate commands (S-4) | 2.4, 2.5 |
| 2.7 | Audit read endpoint; generated cross-tenant suite + route inventory (T-IAM-001/004/005/006/010, T-IAM-008, T-ORG-005) | 2.4–2.6 |
| 2.8 | Frontend shell and pages; Vitest; Playwright journeys | 2.2–2.7 (API stable) |
| 2.9 | OpenAPI snapshot + CI diff (F-14); docs: API_SPEC additions, AUTHZ §2.2 endpoint list, DATA_MODEL, TRACEABILITY, threat-model re-run, DECISION_LOG entries for S-1…S-6 / A-1…A-2; PHASE_2_REPORT | all |

**Commits:** one focused commit per work package (or smaller) on `phase-2/identity-tenancy-mfa`. Merge to `main` only with your approval.

## 8. Risks
| # | Risk | Mitigation |
|---|---|---|
| R-1 | The SQLAlchemy async `after_begin` hook does not fire on every transaction path, so a query runs without `app.org_id` | fails closed (zero rows); T-IAM-013 plus an assertion inside the repository harness that the context equals the expected org |
| R-2 | A definer function becomes a cross-tenant read path | tiny return sets, callable only with a verified session's own `user_id` from the service layer, unit tests on grants and `search_path` |
| R-3 | Timing or response differences leak account existence | dummy hash for unknown e-mails; uniform errors; a test compares the response shapes |
| R-4 | Loss of `IOTN_DATA_KEY` locks every admin out of MFA | key id in each ciphertext; documented backup of `.env` keys; CLI MFA reset (S-4) as the recovery path |
| R-5 | `__Host-`/`Secure` cookies are rejected over plain-HTTP localhost in some browser | verified early in WP2.2 with Playwright; fallback (needs your approval): local-only cookie name without the prefix, never in prod |
| R-6 | Argon2 cost slows the test suite / CI | test-only parameters gated on `IOTN_ENV=test`, refused in prod; one test still runs the production parameters |
| R-7 | Phase 2 grows into password-reset, SSO or custom-role work | scope list in §1; anything beyond it comes back to you |
| R-8 | The generated cross-tenant suite misses routes added later | generator walks the FastAPI route table; a route without a tenant fixture fails the suite |
| R-9 | Synchronous SMTP (A-1) delays requests or loses e-mails | 5 s timeout after commit; `delivery_status` + re-send; outbox in Phase 4 |

## 9. What happens after your review
1. Your decisions on S-1…S-6 (and any objection to A-1/A-2) are recorded in DECISION_LOG. The affected ADRs get implementation notes only. No accepted decision text changes.
2. API_SPEC and AUTHZ §2.2 get the additive endpoint list (§5.3), and TEST_STRATEGY gets the new test ids.
3. Implementation starts with WP2.0, under the standing autonomous-engineering policy. Anything material, security-relevant or outside this plan comes back to you.
