# Phase 2 report: identity, tenancy and admin MFA

- **Date:** 2026-12-31 · **State:** **Phase 2 is complete: signed off by the user on 2026-12-31** (D-35). All ten work packages (WP2.0–WP2.9) passed every required GitHub check (run 52928449720 on `8d969c4`). PR #6 was merged into `main` with the user's approval as merge commit `a2e8fcd` (§7).
- **Authorised by the user (2026-12-31):** design decisions S-1…S-6, A-1 and A-2, with mandatory conditions P2-1…P2-12 (DECISION_LOG D-27…D-34). Plan: [PHASE_2_PLAN.md](PHASE_2_PLAN.md).

## 1. Delivered (by work package)
| WP | Content | Commit |
|---|---|---|
| 2.0 | Settings and keys with fail-closed checks, approved dependencies (licences checked, pinned, audited), platform credentials confined, Clock, domain errors, tenant transaction helper, grants and definer catalogue checks | `c480dde` |
| 2.1 | Migrations 0002–0005: users, sessions, throttle, organisations, memberships, invitations, MFA tables, append-only audit log. FORCE RLS, per-column least-privilege grants, `iotn_definer` lookups | `43cdb4c` |
| 2.2 | Login, logout, session, re-auth and password change. Shared race-safe throttle, hardened `__Host-` cookies, session-bound CSRF, Origin allowlist, audit writer | `e9b3a6b` |
| 2.3 | Admin MFA: RFC 6238 TOTP with replay protection, AES-256-GCM seeds, HMAC'd single-use recovery codes, enrolment proofs (D-29), MFA gate on every permissioned route, CLI bootstrap | `49a6d42` |
| 2.4 | Tenant context, permission dependency, org and member management, escalation rules (incl. concurrency-safe last admin), promotion enrolment e-mail | `9d55ac4` |
| 2.5 | Invitations: create, list, revoke, resend, public preview and accept (tokens in request bodies only), admin invitation as enrolment proof | `dccb5c0` |
| 2.6 | Platform administration (orgs, suspension, admin invitations, health) on a lazily created, confined BYPASSRLS pool. CLI resets: password link, MFA, account status (D-30) | `a03428f` |
| 2.7 | Audit log API, plus security suites generated from the real route table: T-IAM-001, T-IAM-010, T-IAM-005-*, T-IAM-006 | `69e476b` |
| 2.8 | Frontend shell, with all five data states on every data view (`<DataState>`): sign-in, MFA verify and enrolment, invitation accept, password reset, org, members, invitations, audit, account and platform pages. Playwright identity journey | this branch, after `69e476b` |
| 2.9 | OpenAPI contract committed (`contracts/openapi/v1.json`) with a drift test. API_SPEC, AUTHZ_MODEL, DATA_MODEL, DEPLOYMENT_STRATEGY, TEST_STRATEGY, TRACEABILITY and THREAT_MODEL updated. Approved password dataset bundled | this branch, after `69e476b` |

## 2. Security conditions (P2-1…P2-12)
| Id | How it is met | Evidence |
|---|---|---|
| P2-1 | The MFA gate (`authorized_principal`) runs before every permissioned route. Until MFA is complete a session reaches only the AUTHZ §2.2 self-service routes | `test_admin_without_mfa_gets_no_permissions…`, `…promotion_emails_an_enrolment_link…`, frontend `auth.test.tsx` |
| P2-2 | Enrolment tokens: 32 random bytes, SHA-256 at rest, 30 min, bound to one user, consumed by a conditional UPDATE | `test_enrolment_tokens_are_single_use_short_lived_and_bound…` |
| P2-3 | `last_used_step` updated only if the step is newer (atomic) | `test_login_requires_totp_rotates_session_and_rejects_replay` |
| P2-4 | Definer functions are owned by the NOLOGIN `iotn_definer` (column-limited SELECT), use `search_path = pg_catalog, public`, and grant EXECUTE to `iotn_app` only | `find_definer_violations`, `test_definer_functions_are_safe…` (T-IAM-019) |
| P2-5 | ENABLE + FORCE RLS on every tenant table. A catalogue test covers new tables automatically | T-IAM-003, T-IAM-012, T-IAM-013 |
| P2-6 | The platform password is read only in `ops.platform.db`. The engine is created lazily on the first platform request and is not on the shared service container. Import-linter allows a single edge and forbids every ordinary handler module from importing platform code | 4 import contracts kept; `test_platform_password_is_not_part_of_general_settings` |
| P2-7 | `audit_events`: INSERT/SELECT only for app and platform roles; org-less rows insert-only (D-28) | T-IAM-018, `test_audit_log_is_append_only…` |
| P2-8 | Argon2id with m = 19 MiB, t = 2, p = 1, 32-byte hash, 16-byte salt; rehash on login. Fast parameters are refused outside `IOTN_ENV=test` | `identity/passwords.py`, LICENSES.md |
| P2-9 | Keys are `SecretStr`, validated (length, entropy, distinct), and passed only to the api service. Nothing logs them | log-capture tests; `test_bad_keys_fail_closed…` |
| P2-10 | Recovery codes: 80 bits, HMAC-SHA-256, consumed atomically | `test_recovery_codes_work_once` |
| P2-11 | Tokens travel in request bodies or URL fragments only and are never returned or logged. Route templates are logged, never raw paths. A failed reset e-mail invalidates the link instead of printing it | T-IAM-021, `test_new_user_accepts_once_and_the_token_never_leaks`, CLI tests |
| P2-12 | argon2-cffi 25.1.0 (MIT), cryptography 51.0.1 (Apache-2.0/BSD-3), segno 1.6.6 (BSD-3) and transitive packages: licences verified, pinned in `uv.lock`, `pip-audit --strict` clean, backend image 0 critical / 0 high. Password dataset: SecLists NCSC 100k (MIT); its 1,205 entries of 12+ characters are bundled, with source and SHA-256 recorded in LICENSES.md | LICENSES.md |

## 3. Decisions and deviations recorded during implementation
- **Definer-function owner role.** FORCE RLS also binds the table owner. A NOLOGIN, BYPASSRLS `iotn_definer` role with column-limited SELECT therefore owns the definer functions. Created by `infra/postgres/init/02-definer-role.sh`; older volumes run it once (DEPLOYMENT_STRATEGY §4). Within D-27 / P2-4.
- **Invitation tokens in request bodies.** `POST /invitations/preview` and `POST /invitations/accept` replace the proposed `/invitations/{token}` paths, so tokens never reach any access log (P2-11). API_SPEC updated.
- **Pending MFA seed (migration 0006).** Replacing an authenticator keeps the working seed until the new one is confirmed.
- **Throttle refunds on success.** Successful verifications refund the per-IP attempt (TH-31, T-IAM-020). Found by the E2E journey: without it, many admins behind one IP would lock that IP with good attempts.
- **Admin CLI on Windows hosts.** It now uses a selector event loop, which psycopg async requires.

## 4. Commands run and results (2026-12-31, local)
| Check | Command | Result |
|---|---|---|
| Backend format and lint | `uv run ruff format --check src tests` · `uv run ruff check src tests` | clean |
| Types | `uv run mypy` (strict) | no issues, 78 files |
| Module contracts | `uv run lint-imports` | 4 kept, 0 broken |
| Backend tests (unit + integration, real PostgreSQL, Mailpit) | `uv run pytest -q` | **125 passed**, 0 skipped |
| Docs consistency | `uv run python tools/check_docs.py ..` | ALL CHECKS PASSED |
| OpenAPI contract | `tests/unit/test_openapi_contract.py` | passed (24 paths) |
| Dependency audit | `uv export … && uv run pip-audit --strict -r …` | no known vulnerabilities |
| Backend image | `docker scout cves --only-severity critical,high iotnexus-backend:local` | 0 critical / 0 high |
| Vulnerability gate | `uv run python tools/vuln_gate.py --target local` | PASS (79 accepted, D-25) |
| Frontend | `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` | clean · clean · **32 passed** · built |
| E2E (real stack, Chromium) | `npx playwright test` | **2 passed** (health; identity journey) |

## 5. Open items and approvals
1. ~~Common-password dataset download~~: approved and done 2026-12-31 (1,205 entries bundled; LICENSES.md).
2. ~~First GitHub CI run~~: green on run 52928449720 on `8d969c4`; merged as `a2e8fcd` (§7).
3. **Phase 4 dependencies:** outbox-based e-mail delivery (A-1) and `POST /platform/outbox/{id}/requeue`.
4. **Later phases:** T-IAM-014 (workers), WebSocket and export isolation tests.

## 6. Final verification (2026-12-31, local, final code)
- **Backend:** ruff clean, mypy strict clean, 4 import contracts kept, **125 tests passed** (unit + integration, real PostgreSQL and Mailpit), `pip-audit --strict` clean, local vulnerability gate PASS.
- **Backend image:** rebuilt with the bundled denylist; 0 critical / 0 high.
- **Frontend:** lint and typecheck clean, **32 unit tests passed** (axe included), build OK, `npm audit` 0 vulnerabilities.
- **E2E (Chromium, real stack): 2 passed.** The identity journey covers:
  1. CLI platform-admin bootstrap;
  2. password, then TOTP;
  3. hardened `__Host-` cookies verified over `http://127.0.0.1` (R-5 closed);
  4. create an org;
  5. admin invitation via Mailpit;
  6. a forged org URL shows "not found";
  7. accept from the fragment link (token removed from the address bar);
  8. MFA enrolment with the e-mailed proof, and recovery codes shown once;
  9. org and member pages;
  10. axe with no violations on two pages.
- **Synthetic data only:** the E2E run creates synthetic users in the local dev database. CI uses an ephemeral stack. No real data was touched (I-1).

## 7. Review, CI, merge and sign-off (2026-12-31)
- **Review fixes on PR #6:**
  - `36975ad`: the Codex P2 finding. Cleanup before a 401 (deleting an expired session, revoking a deactivated user's sessions) was rolled back because the error was raised inside the transaction. It now commits first. Two regression tests failed before the fix. The other raise-in-transaction sites were audited: none needed a change.
  - `8d969c4`: CI end-to-end found a real race. React StrictMode started MFA enrolment twice, and each start replaced the pending secret. Enrolment now starts exactly once, and fragment tokens are read purely. The regression test failed with 2 requests on the old code.
- **GitHub CI:** run 52928449720 on `8d969c4`, all three required checks passed:

  | Required check | Result |
  |---|---|
  | `backend-static-and-unit` | pass (32 s) |
  | `frontend-static-unit-build` | pass (26 s) |
  | `integration` | pass (1 min 55 s) |

- **Merge:** with the user's explicit approval, PR #6 was merged on 2026-12-31 as merge commit `a2e8fcd`, pinned to head `8d969c4`.
- **Sign-off:** the user signed off Phase 2 as complete on 2026-12-31 (DECISION_LOG D-35).
- **Branch:** `phase-2/identity-tenancy-mfa` is kept.
- **Phase 3:** not started; it needs the user's explicit authorisation.

