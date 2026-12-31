# ADR-0006 — Authentication: in-app server-side sessions, invite-only onboarding

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-6/D-7) · **Approval: required** (security posture + account lifecycle policy) · **Date:** 2026-12-30

## Condition of acceptance (user, 2026-12-30)
**C-6.1: MFA is mandatory for platform administrators and organisation administrators before any production release** (UR-6). Release gate: Phase 9 cannot exit without it. Planned approach, to be confirmed in Phase 2 design review:
- **When:** built in **Phase 2** together with sessions (cheaper than retrofitting), not deferred to the release.
- **Factor:** TOTP (RFC 6238, SHA-1, 6 digits, 30 s, ±1 step), implemented with stdlib `hmac` and verified against the RFC 6238 test vectors (no new dependency). Plus 10 single-use recovery codes, stored hashed. WebAuthn/passkeys are a later improvement (new ADR).
- **Enforcement:**
  - A user with `is_platform_admin` or any active `org_admin` membership must complete the TOTP step at every login. Until then the session is `mfa_pending` and grants **no** permission, not only admin ones. The session records `mfa_verified_at`. A user who becomes an org admin is moved to `mfa_pending` at their next request until enrolled and verified (AUTHZ_MODEL §2.3).
  - Granting `org_admin` to an unenrolled user forces enrollment at their next request.
  - TOTP attempts are throttled like passwords.
  - Disabling MFA requires re-authentication and is audited.
- **Secrets:** TOTP seeds are encrypted at rest with AES-GCM under `IOTN_DATA_KEY`, never logged, and shown once at enrollment (QR + text).
- **Production check:** with `IOTN_ENV=prod`, the API refuses to start if `IOTN_REQUIRE_ADMIN_MFA` is false. In local/test it defaults to true. Test fixtures enrol programmatically, and demo seed users are enrolled with the seed printing the TOTP secret, LOCAL DEMO ONLY.
- **Tests:** T-IAM-015.
- Non-admin roles: MFA optional in release 1 (residual risk RR-01, narrowed).
- **Requirements:** FR-IAM-001/007/008/009, FR-ORG-003/004, NFR-SEC-003/004, SRS §9 open decision 5

## Context
Browser SPA served from the same site as the API. No SSO requirement stated. Local-only, free tooling. We need revocation, logout, expiry, brute-force controls and CSRF protection, and WebSocket authentication must use the same mechanism.

## Options
| Option | Pros | Cons |
|---|---|---|
| A. **Self-hosted Keycloak (OIDC)** | Standards-based; MFA/SSO built in | +1 heavy stateful service (~0.75–1 GB RAM); realm config/backup; token handling still needed in API and WS; tenancy still ours |
| B. **JWT access (short) + refresh tokens** | Stateless API checks | Revocation needs a denylist (state anyway); token storage in the browser is an XSS risk; refresh rotation complexity |
| C. **Opaque server-side sessions in PostgreSQL, HttpOnly cookie** | Instant revocation; no tokens in JS; same cookie authenticates WS; simplest correct option for a same-site SPA | DB lookup per request (indexed, cacheable); needs CSRF defence |

## Decision (proposed)
Option C, with a seam (`identity` module `Authenticator`) so OIDC/SSO can be added later.

- **Passwords:** Argon2id (`argon2-cffi`, OWASP parameters: m = 19 MiB, t = 2, p = 1; rehash on login when parameters change). Minimum 12 characters, checked against a bundled common-password list. No composition rules (NIST 800-63B).
- **Session token:** 32 random bytes; the cookie holds the token, the DB stores only `SHA-256(token)`. Cookie `__Host-iotn_session`, `HttpOnly; Secure; SameSite=Lax; Path=/`. (Locally, `Secure` cookies on `http://localhost` are accepted by modern browsers; verified in Phase 2.)
- **Lifetime:** idle timeout 30 min (sliding; this "refresh" satisfies FR-IAM-007), absolute lifetime 12 h, then re-login. New session id on login (prevents session fixation). Logout deletes the row. Password change, user deactivation or membership removal revokes all of that user's sessions.
- **CSRF:** `SameSite=Lax`, plus a double-submit token (`iotn_csrf` cookie readable by JS, echoed in an `X-CSRF-Token` header) on every unsafe method, plus an `Origin`/`Referer` allowlist check.
- **Brute force (FR-IAM-009):** `auth_throttle` table in Postgres (no Redis):
  - per (normalised email) and per IP, sliding 15-minute window;
  - after 5 failures, progressive delay; after 10 failures, temporary lock for 15 min;
  - generic "invalid credentials" message (no account enumeration);
  - every failure and lockout is audited.
- **Onboarding (invite-only, no public sign-up in v1):**
  - The first platform admin is created with a CLI (`iotnexus admin create-platform-admin`), so no default password is ever shipped.
  - A platform admin creates an organisation and invites its first org admin.
  - Org admins invite members with a role. An invitation is a single-use token (stored hashed), valid 72 h, bound to an email, and revocable.
  - Accepting an invitation creates the user or joins an existing one.
  - Locally, emails go to **Mailpit** (SMTP sink, no real delivery).
  - Demo seed data creates clearly labelled local-only demo users (credentials in `.env.example`/seed docs, marked LOCAL DEMO ONLY).
- **Multi-org users:** a user may hold memberships in several orgs. The active org is part of the URL (ADR-0005).
- **Out of scope v1 (documented limitation):** MFA for non-admin roles (admins: mandatory, see C-6.1), SSO/OIDC, password reset by email (admin-initiated reset only), "remember me".

## Rationale
Option C is the fewest moving parts that meet every FR-IAM requirement, with instant revocation. Keycloak's benefits (MFA, SSO) are not v1 requirements, and it would add the heaviest service in the stack.

## Consequences
- An authenticated request costs one indexed lookup on `user_sessions(token_hash)`; `last_seen_at` is updated at most once per minute to limit writes.
- The API must serve the SPA from the same site (dev: Vite proxy; prod: reverse proxy). Cross-site deployment would need this ADR revisited.

## Risks
- MFA is optional for non-admin roles → account takeover of an engineer/operator/analyst is mitigated only by throttling and strong passwords. Recorded as RR-01 (narrowed by C-6.1).
