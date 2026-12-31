# Phase 1 report — Repository, infrastructure, backend and frontend foundation

- **Date:** 2026-12-30, updated 2026-12-31 · **State:** backend, infrastructure **and frontend (WP5)** scope **complete**. All three required GitHub Actions checks passed on commit `0e2d055` (run 52841624183), and PR #1 was merged into `main` by the user's approval as merge commit `4d67d8b` (2026-12-31). All Phase 1 exit criteria are met. **Phase 1 is complete: signed off by the user on 2026-12-31** (D-26, §13). Phase 2 is on hold until the user explicitly authorises it.
- **Authorised scope (user, 2026-12-30):** "Do WP1–4, WP7, WP8 and backend CI now; the frontend waits for Node 24."

## 1. Prerequisites (verified 2026-12-30, read-only)
| Item | State | Effect |
|---|---|---|
| D-20 Node.js 24 | ✅ installed by the user; verified 2026-12-31 from the execution environment: node v24.24.0, npm 11.21.3 | WP5 unblocked and delivered (§11) |
| D-21 GitHub settings | ✅ secret scanning ✅, push protection ✅ (2026-12-30); `main` protection ✅ (ruleset `main-protection`, 2026-12-31) | was required before the first push; set before it |

## 2. Delivered
| WP | Delivered | Key files |
|---|---|---|
| WP1 hygiene | `.gitignore` (`.env*` except the example), `.gitattributes` (LF for container scripts), `.env.example` (placeholders only), `iotnexus dev init-secrets` (random secrets, mode 600, never overwrites, values never printed) | `.gitignore`, `.env.example`, `backend/src/iotnexus/dev/secrets.py` |
| WP2 stack | Compose: PostgreSQL 18.7 + TimescaleDB 2.32.3 (2.32.2 until 2026-12-31), Mosquitto 2.1.4 (dynsec, no anonymous, no retain, 16 KiB packets), Mailpit 1.35.1, one-shot `migrate` and `mosquitto-init`, `api`/`ingest`/`worker`. **All images pinned by digest**, all ports on 127.0.0.1, non-root processes (backend 10001, mosquitto 1883, postgres 70, mailpit 65534), `no-new-privileges`, read-only backend containers, DB roles `iotn_owner`/`iotn_app`/`iotn_platform` (BYPASSRLS only on platform), separate `iotn_test_main` test DB, **TimescaleDB telemetry off** | `infra/compose.yaml`, `infra/versions.lock`, `infra/postgres/init/…`, `infra/mosquitto/…` |
| WP3 backend | Settings (`SecretStr`), JSON logs with recursive secret redaction, request IDs, error envelope (no input or exception echo), `/healthz` vs `/readyz` (DB + migration head), internal-only `/metrics` (route-template labels), CLI entrypoints. Migration 0001: default privileges + `iotn_current_org()`. RLS catalogue harness. Import-linter contracts. I-1 test-DB guard | `backend/src/iotnexus/**`, `backend/Dockerfile` |
| WP4 guards | **Disk guard** (50 GiB start floor, mandatory 40 GiB floor, ≤ 5 GiB, ≤ 15 min; caps cannot be loosened). **Retention guard** (shortening refused without a user approval id; audited) + `iotnexus ops retention-set` | `ops/disk_guard.py`, `ops/retention.py` |
| WP6 backend CI | `.github/workflows/ci.yml` (lint, format, mypy, import contracts, unit, pip-audit; fresh-runner stack + integration = clean-setup check), actions pinned by SHA; `dependabot.yml` | `.github/` |
| WP7 README | "Getting started (Phase 1)" appended; original text kept | `README.md` |
| WP8 MX-1 | Bounded storage measurement + MX-1b rollup follow-up; backup/restore verified; ADR-0009 rev. 4 | `backend/tools/mx1_storage.py`, `docs/measurements/` |
| Docs | LICENSES (C-4.3), traceability statuses, threat model RR-08, deployment ports, standards layout, decision log | `docs/…` |

## 3. Commands run and actual results (final run, 2026-12-30)
| Check | Command (from `backend/`) | Result |
|---|---|---|
| Lint | `uv run ruff check .` | All checks passed |
| Format | `uv run ruff format --check .` | 28 files already formatted |
| Types | `uv run mypy` (strict, `src`) · `uv run mypy --strict tools/mx1_storage.py` | no issues (23 files) · no issues |
| Module contracts (T-ENG-001) | `uv run lint-imports` | 2 kept, 0 broken |
| Tests | `uv run pytest` | **37 passed** (31 unit, 6 integration; re-run 2026-12-30 after the D-25 work), 1 warning (third-party `starlette.testclient` deprecation) |
| Dependency audit | `uv export … && uv run pip-audit --strict -r …` | No known vulnerabilities |
| Clean setup (T-NFR-PORT-001) | README steps verbatim in a copy of the tree without ignored files, isolated Compose project | fresh secrets → all services healthy → `/readyz` 200 → static checks clean → 29 passed; throwaway project removed; dev volumes untouched |
| Live stack | `docker compose … ps`, `curl /readyz` on all roles | 6 services healthy; all roles `ready`, migrations `at_head` |
| Docs consistency | `check_docs.py` | all checks passed (after this report exists); 77/77 traced; SRS texts identical to `HEAD` |

**Tests by catalogue id:**
- T-OPS-002 (liveness vs readiness; unreachable DB fails for the right reason);
- T-OPS-003 (redaction);
- T-OPS-004 subset (HTTP metrics, internal only);
- T-OPS-005 (downgrade to base / upgrade to head);
- T-OPS-007 (versions, extension allow-list, telemetry off);
- T-OPS-008 (disk guard);
- T-OPS-009 (retention guard, including an injection attempt);
- T-IAM-003/012 harness self-test (a probe table without RLS is detected; with FORCE RLS: deny without context, tenant-scoped with context, cross-tenant insert rejected, context gone in the next transaction);
- role attributes;
- the I-1 guard;
- digest-pinning drift tests;
- secret generation;
- config errors don't leak secrets.

**Not run:** GitHub Actions itself (needs a push); TLS listener (Phase 8). Frontend results: §11.

## 4. Problems found and fixed during the phase
1. **SQLAlchemy 2.1 no longer bundles `greenlet`**: the containers crash-looped on first start. Fixed with `sqlalchemy[asyncio]`.
2. **TimescaleDB telemetry was `basic`**, not off. I had used the wrong image variable (`TS_TELEMETRY`). Now `TIMESCALEDB_TELEMETRY=off` **and** `-c timescaledb.telemetry_level=off`; T-OPS-007 caught it.
3. **Windows-only test false positive:** psycopg async cannot use the Proactor event loop, so the "DB unreachable" unit test passed for the wrong reason. Fixed the loop policy in tests, and the test now asserts the cause (`OperationalError`).
4. **Backend image CVEs from the bundled pip/setuptools** were removed from the runtime image (9 high → 1 high).
5. **MX-1 tool bugs:** SQL `%` vs psycopg placeholders, and `CREATE EXTENSION` already existing in the restore DB. **A failure traceback printed the throwaway scratch DB password to a local task log.** The container was already destroyed, so the exposure was minimal, but my "never printed" claim was false at that point. Fixed: failing `docker` calls never echo their arguments.
6. **My mypy check was masked by a shell pipe once.** It was caught on re-check and fixed; the final runs use exit codes.

## 5. Security and tenant-isolation checks
- No secret in any tracked file: `.env` is ignored and verified with `git check-ignore`; `.env.example` has placeholders only.
- Least-privilege DB roles verified by test; the app role cannot bypass RLS; the RLS harness was proven to detect a missing policy.
- **Image scan (`docker scout`, C-4.4), recorded as RR-08:**
  - TimescaleDB **5 critical / 54 high**, mostly Go 1.24.6 stdlib in bundled tools, plus fixable Alpine packages;
  - Mosquitto **0 / 20**, fixable upstream (openssl, sqlite, busybox, musl);
  - Mailpit 0 / 1;
  - backend **2 / 1**, all in Debian `perl`, no fix published, never invoked. **Remediated 2026-12-30 by removing perl-base: backend now 0 / 0.**

  **Decision requested (§7).**

## 6. Known gaps and technical debt
- `sim`, `test` and `observability` Compose profiles are not stubbed (no placeholders); they arrive with their phases.
- The retention guard's audit sink logs only (no `audit_events` table until Phase 2).
- Mosquitto dynsec default ACLs are hardened in Phase 3 with the broker verification gate (G-BRK). The broker currently refuses anonymous access, but per-device roles don't exist yet.
- T-OPS-004 covers HTTP metrics only; ingest, outbox and WS metrics come with their phases.
- One deprecation warning from `starlette.testclient` (upstream).

## 7. Decisions requested

**Recorded 2026-12-30:**
- Decision 1 → **D-12 accepted (final)** at 30 d / 180 d / 2 y.
- Decision 2 → **D-25 is CONDITIONAL.** The user approved the concept of a local-only exception but asked for complete evidence first. That evidence is now documented in [security/VULNERABILITY_REVIEW_D25.md](security/VULNERABILITY_REVIEW_D25.md): 83 exact CVE IDs, an exploitability classification, fixes, the Perl analysis, exposure verification, and the enforced gate G-VULN (`tools/vuln_gate.py`: local PASS, non-local FAIL by design). **Accepted by the user for local development only (2026-12-30)**, and backend `perl-base` removed (backend image now 0 critical / 0 high).
- Decision 3 → **approved 2026-12-31**: `main` ruleset created, branch pushed, PR #1 opened; after green CI the user approved the merge (merge commit `4d67d8b`).

1. **D-12 final acceptance:** MX-1 is done (measurements/MX-1.md, ADR-0009 rev. 4). Recommendation: option A (30 d / 180 d / 2 y), ≈ 215–261 GB at W2 with headroom.
2. **Third-party image CVEs (RR-08):** options:
   - (a) accept for local development only, with a mandatory fix before any non-local deployment (recommended);
   - (b) build thin derived images now (`apk upgrade`, remove unused Go tools), trading reproducibility for fewer CVEs;
   - (c) wait for upstream rebuilds and re-scan weekly via Dependabot.
3. **Commit/push** of Phase 0 docs + Phase 1 on a branch with a PR. Needs `main` protection (D-21) first.

## 8. Exit criteria (PROJECT_PLAN Phase 1)
| Criterion | Evidence | State |
|---|---|---|
| Clean setup succeeds from documented instructions | clean-setup run (§3); CI on a fresh runner (§13) | ✅ |
| Services start and health checks behave correctly | 6/6 healthy; T-OPS-002 incl. unreachable DB | ✅ |
| CI checks run successfully | all three required checks green on `0e2d055`, run 52841624183 (§13) | ✅ |
| No secrets committed | `.env` ignored; pre-push privacy and secret scan; `check_docs.py` in CI | ✅ |
| Frontend skeleton + frontend CI | §11: lint, typecheck, 23 unit tests, build and E2E green locally; `frontend-static-unit-build` green in CI (§13) | ✅ |

All exit criteria are met. **Phase 1 was signed off by the user on 2026-12-31** (D-26).

## 9. Next
- ~~First green CI run on PR #1, then the merge decision~~ (done, §13).
- ~~User sign-off of Phase 1~~ (done 2026-12-31, D-26).
- Then Phase 2, **on hold until the user explicitly authorises it** (identity, tenancy, admin MFA): recommended model **Opus**.

## 10. Phase 1 completion checklist (as of 2026-12-31)
All items are closed (☑).

| # | Item | State | Evidence / blocker |
|---|---|---|---|
| 1 | Repository hygiene (WP1): `.gitignore`, `.gitattributes`, `.env.example`, `init-secrets` | ☑ | §2; `.env` ignored (`git check-ignore`) |
| 2 | Local stack (WP2): pinned digests, localhost-only ports, non-root, telemetry off | ☑ | §2, §3; T-OPS-007, T-OPS-010 |
| 3 | Backend skeleton (WP3): health/readiness, logs, errors, metrics, migrations, RLS harness, module contracts | ☑ | §3: 37 tests pass, strict mypy, 2 contracts kept |
| 4 | Guards (WP4): disk guard, retention guard | ☑ | T-OPS-008, T-OPS-009 |
| 5 | Backend CI workflow (WP6) **written and run locally** | ☑ | same commands green locally |
| 6 | **Backend + frontend CI executed on GitHub Actions** | ☑ | run 52841624183 on `0e2d055`: `backend-static-and-unit`, `frontend-static-unit-build`, `integration` all passed (§13) |
| 7 | Frontend skeleton (WP5) + frontend CI jobs | ☑ | §11: strict TS, lint + a11y, 23 unit tests, build, E2E against the real stack; CI jobs added |
| 8 | README getting started (WP7) + clean-setup check | ☑ | clean-setup run in an isolated copy (§3) |
| 9 | MX-1 storage measurement (WP8) + D-12 final | ☑ | measurements/MX-1.md; ADR-0009 rev. 4; D-12 accepted |
| 10 | TimescaleDB validation C-4.1–C-4.4 | ☑ | versions.lock, T-OPS-007, LICENSES.md, image scan |
| 11 | C-4.5 extension-update rehearsal | ☑ | 2.32.2 → 2.32.3 PASS on populated synthetic data (§12) |
| 12 | Image vulnerability review (D-25) | ☑ | accepted for local development only; gate G-VULN implemented (T-OPS-011): local PASS, non-local blocks 79 findings |
| 13 | Backend Perl remediation | ☑ | perl-base force-removed; backend image 0C/0H; roles healthy and ready |
| 14 | No secrets committed | ☑ | pre-push scan clean; `.env` ignored; repo is public, so `check_docs.py` privacy checks run in CI |
| 15 | Docs consistency: 77 SRS texts unchanged and traced | ☑ | checker ALL PASSED; SRS diff against HEAD clean |

Item 6 was the last open item; it closed on 2026-12-31 (§13).

## 11. WP5 frontend skeleton and frontend CI (2026-12-31)
**Scope (user, 2026-12-31):** "Proceed with WP5 (frontend skeleton) and the frontend CI jobs from the approved Phase 1 plan." No architectural decision was changed. ADR-0011 gained implementation notes only (the ESLint 9 pin, deferred OpenAPI types).

### Delivered
- **Project setup:** `frontend/` with Vite 8 + React 19 + TypeScript 6. TypeScript runs `strict` plus `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noPropertyAccessFromIndexSignature` and unused-code checks.
- **Linting:** ESLint 9 with `strictTypeChecked`, `jsx-a11y/strict`, react-hooks, and a rule banning raw HTML injection (TH-09). Prettier for formatting.
- **Tests:** Vitest + jsdom + Testing Library + axe-core; Playwright E2E.
- **App shell:** skip link, header (build mode), primary navigation, `<main>` landmark. Design tokens with light/dark modes and status colours paired with icons (never colour alone). Responsive below 48 rem.
- **Shared `DataState` component:** loading, error + retry, empty, stale, success.
- **System health page:**
  - polls the **real** `/readyz` every 10 s through TanStack Query;
  - validates the response at runtime, 5 s timeout;
  - shows 503 as "Not ready" (a degraded status, not a crash);
  - after a failed refresh, keeps the last data, marked stale; also stale after 30 s;
  - "Check now" button; last-checked time.
- **Dev server:** 127.0.0.1:15173 (strict port), proxying `/readyz`, `/healthz` and `/api` to the API (same origin, ADR-0006).
- **CI (`.github/workflows/ci.yml`):**
  - a new `frontend-static-unit-build` job: `npm ci`, lint, format check, typecheck, unit tests, build, `npm audit --audit-level=high`;
  - the stack job is renamed `integration`; it now depends on both static jobs and also runs the Playwright E2E test against the running stack;
  - `actions/setup-node` is SHA-pinned (v7.2.0); all 7 action references are SHA-pinned.

### Commands run and results (2026-12-31, from the execution environment)
| Check | Command (from `frontend/`) | Result |
|---|---|---|
| Toolchain | `node --version`, `npm --version` | v24.24.0, 11.21.3 |
| Install | `npm ci` | 0 vulnerabilities |
| Lint | `npm run lint` | pass (0 warnings allowed) |
| Lint self-check | temporary probe file with `any`, a click on a `div`, and `dangerouslySetInnerHTML` | **5 errors raised as expected** (TypeScript, jsx-a11y, custom ban); probe removed |
| Format | `npm run format:check` | pass |
| Types | `npm run typecheck` (`tsc -b`, strict) | pass |
| Unit tests | `npm test` | **23 passed** (2 files): response validation (6 invalid shapes), fetch outcomes (200, 503, 500, inconsistent, network, non-JSON), page states (loading → ready, not ready, unreachable + retry, invalid body, stale after a failed refresh), staleness rule, shell landmarks and skip link, `/` redirect, 404 page, **axe: 0 violations** (contrast rule disabled in jsdom, which has no layout) |
| Build | `npm run build` | pass: 296 kB JS (93 kB gzip), 4.4 kB CSS |
| Dependency audit | `npm audit --audit-level=high` | 0 vulnerabilities |
| CI workflow | parsed with PyYAML | 3 jobs; `integration` needs both static jobs; 7/7 actions SHA-pinned; `contents: read` |

### Frontend ↔ backend integration (against the existing Docker stack)
| Check | Result |
|---|---|
| Playwright E2E (`npm run e2e`, Chromium, real backend through the Vite proxy) | **1 passed**. The first run failed on **my test's locator** ("Ready" vs the badge text "✓ Ready"); the page snapshot showed correct live data. The locator was fixed to assert the icon plus text, then the test passed |
| `/readyz` through the proxy | 200 `{"status":"ready","role":"api","checks":{"database":"ok","migrations":"at_head"}}` |
| Dev server binding | listening on **127.0.0.1:15173 only** |
| **Degraded path, live** | Postgres container stopped (volume untouched): proxy returned **503** `not_ready` / `database: unreachable`, and the page showed "! Not ready" and "✕ Unreachable" (checked in a browser). Postgres restarted: back to 200 and "Ready"; all 6 services healthy |
| Cleanup | the dev server I started was stopped (only that process) |

### Not done / limitations (Phase 1 scope)
- **Frontend CI has not run on GitHub:** this is the same outstanding item as the backend (needs `main` protection + push approval).
- **CSP header:** the T-UI-SEC-001 lint half is done; the CSP header comes with the Nginx/prod-like serving in Phase 8.
- **Keyboard-only E2E and full WCAG review:** Phases 5–7 (T-NFR-UX-002).
- **No generated OpenAPI types yet:** no `/api/v1` routes exist.

### Files added or changed in WP5
- **Added:**
  - `frontend/package.json`, `package-lock.json`;
  - `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`;
  - `vite.config.ts`, `eslint.config.js`, `.prettierrc.json`, `.prettierignore`, `index.html`, `playwright.config.ts`;
  - `src/main.tsx`, `src/App.tsx`;
  - `src/components/{AppShell,NotFoundPage,StatusBadge,DataState}.tsx`;
  - `src/features/health/{api.ts,HealthPage.tsx,api.test.ts,HealthPage.test.tsx}`;
  - `src/styles/{tokens,global}.css`, `src/test/setup.ts`;
  - `e2e/health.spec.ts`.
- **Changed:**
  - `.github/workflows/ci.yml`, `README.md`;
  - `docs/{PHASE_1_REPORT,TRACEABILITY,DECISION_LOG,DEPLOYMENT_STRATEGY,ROADMAP,LICENSES}.md`;
  - `docs/adr/0011-languages-and-toolchain.md`.

## 12. Updates 2026-12-31 (after the PR was opened)
- **PR #1 and review:**
  - Codex found a real gap in the vulnerability gate: non-local mode skipped Mailpit findings without proving that Mailpit wasn't deployed.
  - Fixed in `a097011`: the gate now needs `--deploy-images` and fails if a dev-only image is listed. Three new tests; 39 backend tests pass.
  - The review thread was answered and resolved. Copilot posted only "quota exhausted", which isn't a code finding.
- **CI on GitHub: blocked outside the code.**
  - Run 52817319437 (head `a097011`) and its re-run stayed `queued` with no runner assigned for more than 50 minutes. An earlier run for `8b2e0bc` was cancelled by the workflow's concurrency group when the fix was pushed.
  - Ruled out: GitHub Actions status (operational, no incidents), repository Actions permissions (enabled, all actions allowed), the `ubuntu-24.04` label (supported) and workflow validity (an invalid workflow fails at once).
  - This repository has never had a job start, and neither have the owner's other repositories. That points to an account-level hold the owner has to check.
  - Parked at the user's request (2026-12-31); resume when runners are available.
  - Resolved later the same day: runners started and the run for `0e2d055` went green (§13).
- **C-4.5 done:**
  - The TimescaleDB extension update 2.32.2 → 2.32.3 was rehearsed on 259,200 synthetic rows, with compressed chunks and a continuous aggregate. **PASS**: data identical by md5, and writes, refresh and (de)compression all work after the update.
  - Evidence: [measurements/C-4.5-extension-update.md](measurements/C-4.5-extension-update.md). The procedure is in DEPLOYMENT_STRATEGY §4.
- **TimescaleDB pin bumped to 2.32.3, following the rehearsed procedure:**
  - The new image's scan has no critical or high finding that isn't already accepted under D-25 (55 unique, all on the list), and it fixes one (CVE-2026-86140, libxml2, moved to `remediated`). No new vulnerability acceptance was needed.
  - The TSL build was re-checked.
  - The local stack was upgraded in place with `ALTER EXTENSION timescaledb UPDATE` in each database. T-OPS-007 now asserts 2.32.3.

## 13. CI result and merge (2026-12-31)
- **CI:** GitHub Actions run [52841624183](https://github.com/piyush30405/iot-nexus/actions/runs/52841624183) on commit `0e2d055` (the PR head at merge time):

  | Required check | Result | Duration |
  |---|---|---|
  | `backend-static-and-unit` | pass | 21 s |
  | `frontend-static-unit-build` | pass | 26 s |
  | `integration` | pass | 1 min 45 s |

  No code change was needed: the earlier runs never started because no runner was assigned (§12).
- **Merge:** with the user's explicit approval, PR #1 (`phase-1/foundation` → `main`) was merged on 2026-12-31 as merge commit `4d67d8b`. The merge was pinned to head `0e2d055`, so the merged code is exactly the code CI verified. A merge commit (not squash) keeps the six focused Phase 1 commits.
- **Branch:** `phase-1/foundation` is kept, at the user's request.
- **Phase 2:** on hold until the user explicitly authorises it.
- **Docs follow-up:** PR #4 recorded the CI result and merge, and cleared stale status references. It was merged with the user's approval as `6175338`, after its three required checks passed on `1fc2de2`.
- **Sign-off:** the user signed off Phase 1 as complete on 2026-12-31 (DECISION_LOG D-26).
