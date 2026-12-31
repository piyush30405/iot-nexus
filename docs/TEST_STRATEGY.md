# Test strategy — IoT Nexus 2.0

- **Status:** Proposed (Phase 0) · **Requirements:** NFR-TEST-001, MASTER_BUILD_PROMPT §5, CLAUDE.md quality gates

## 1. Principles
1. **Evidence over claims.** A requirement is "Verified" only with a passing test id, the commit SHA and the CI run or local command output recorded in [TRACEABILITY.md](TRACEABILITY.md). Skipped, flaky or quarantined tests are reported as such.
2. **Real dependencies at integration level.** PostgreSQL/TimescaleDB and Mosquitto run in Compose for integration and E2E tests. Isolation and RLS bugs do not show up against mocks.
3. **Negative tests are first-class.** Every tenant-scoped endpoint gets a generated cross-tenant test. Every quarantine reason has a test.
4. **Deterministic.** The simulator and test data are seeded, time is injectable (a `Clock` port), and no test depends on wall-clock sleeps longer than polling with a timeout.
5. Never weaken an assertion or skip a test to get a green build (CLAUDE.md).
6. **Test data isolation (I-1):** tests may create and destroy only isolated test databases and synthetic data. They never connect to, read or delete real user data or production data. The test harness refuses to run unless the database name carries the `iotn_test_` prefix and `IOTN_ENV` is `test`.

## 2. Levels and tooling
| Level | Scope | Tools | Runs |
|---|---|---|---|
| Static | format, lint, types, security lint, module contracts | ruff (incl. `S`), mypy --strict, import-linter; ESLint + jsx-a11y, tsc, Prettier | pre-commit + every CI run |
| Unit | pure domain logic: rule state machine, lifecycle FSMs, permission policy, payload validation, CSV escaping, bucket routing, backoff | pytest, hypothesis (property tests for contracts and escaping); Vitest | every CI run, < 60 s |
| Integration | API + DB (RLS, migrations), ingest + broker + DB, worker + outbox, notification senders against local sinks | pytest + httpx AsyncClient; Compose `test` profile (postgres, mosquitto, mailpit, webhook sink) | every CI run |
| Contract | OpenAPI snapshot diff; MQTT JSON Schema generated from models; frontend types regenerated and type-checked | openapi diff in CI, `openapi-typescript` | every CI run |
| E2E | journeys A–E through the browser with the simulator | Playwright (Chromium in CI; Firefox locally) + axe-core | every PR to `main` |
| Accessibility | axe on every page in E2E; keyboard-only journey runs | @axe-core/playwright | with E2E |
| Performance | W2 sustained, W3 burst, API p95 (full-rate W2/W3 only in an approved non-local environment, C-12.7; local runs are scaled and disk-guarded) | simulator in load mode + Prometheus metrics; reports with hardware/OS/versions | Phase 8 (and on demand) |
| Resilience | DB stop/start during ingest, broker restart, worker kill, webhook sink down | scripted Compose fault injection in pytest | Phase 4/6/8 |
| Security | dependency audit, secret scan, authz matrix tests, SSRF tests; OpenAPI fuzzing considered for Phase 8 (Schemathesis needs dependency approval) | pip-audit, npm audit, GitHub push protection | CI + Phase 8 |
| Recovery | backup → wipe → restore → verify counts and checksums | scripted | Phase 8 |

## 3. Environments
- **Local:** `docker compose --profile test up -d`, then `uv run pytest` / `npm test` / `npx playwright test`.
- **CI (GitHub Actions):** the same Compose file. Ports bind to loopback inside the runner. No external network calls in tests (webhook sink and Mailpit are local).
- **Isolation:** each integration test gets a fresh transaction or a truncated schema. Tenants are created by factories per test. Tests never share mutable fixtures across workers.

## 4. Test catalogue (planned ids)
Ids are stable; [TRACEABILITY.md](TRACEABILITY.md) maps them to requirements.

**Identity / tenancy**
- T-IAM-001: protected routes return 401 without a session (route inventory).
- T-IAM-002: memberships and roles.
- T-IAM-003: catalogue — every `organization_id` table has RLS enabled and forced.
- T-IAM-004: forged `org_id` without membership → 404.
- T-IAM-005-*: generated cross-tenant read/update/delete/list for **every** resource, including nested resources.
- T-IAM-006: 404/403 non-disclosure.
- T-IAM-007: idle/absolute expiry, logout, revocation on password change or deactivation.
- T-IAM-008: audit emitted for sensitive actions.
- T-IAM-009: throttling, lockout, no enumeration.
- T-IAM-010: every route declares a permission (deny by default).
- T-IAM-011: CSRF and Origin rejection.
- T-IAM-012: `iotn_app` without context sees 0 rows in every tenant table.
- T-IAM-013 (UR-2, connection pooling):
  - a pooled connection used for org A, returned and re-checked out without context, sees 0 rows;
  - concurrent interleaved transactions for orgs A and B on a small pool (size 2) never see each other's rows;
  - after a transaction error/rollback the next checkout carries no context;
  - lint asserts there is no session-level `SET app.*` anywhere.
- T-IAM-014 (UR-2, background workers):
  - a job for org A referencing an org-B resource is refused (dead + audited, no side effect);
  - a job without `organization_id` is refused;
  - every handler runs with `app.org_id` equal to the job's org (asserted inside the handler harness);
  - the scheduler jobs (offline detection, housekeeping) touch each org only under that org's context.
- T-IAM-015 (C-6.1, admin MFA):
  - TOTP matches the RFC 6238 vectors;
  - an unenrolled platform/org admin is blocked from admin permissions;
  - the password-only session cannot reach admin routes;
  - recovery codes are single-use;
  - TOTP attempts are throttled;
  - disabling MFA requires re-auth and is audited;
  - prod mode refuses to start with enforcement off.

- T-IAM-016 (C-15.1): with two `api` instances on one DB:
  - login, MFA, invitation and re-auth failures are counted jointly;
  - a lock set through one instance is enforced by the other;
  - 50 parallel bad attempts across both never exceed the threshold before the lock applies (race-safe);
  - the throttle store being unavailable gives 503 (fail closed);
  - the general per-instance limiter cannot raise or bypass these limits.
- T-IAM-017 (C-14.3/14.4):
  - the role→permission map in `orgs/policy.py` equals the AUTHZ_MODEL §2 catalogue (parsed from the doc);
  - every route's declared permission exists in the catalogue;
  - no role-name comparison exists outside `orgs/policy.py` (AST lint);
  - the escalation rules are evaluated on permission sets.

- T-IAM-018 (Phase 2, F-6/P2-6/P2-7): grants catalogue: the platform role cannot read credential tables, password hashes or invitation token hashes; the app role cannot UPDATE, DELETE or TRUNCATE the audit log, nor set `is_platform_admin` or account status.
- T-IAM-019 (Phase 2, D-27/P2-4): every `SECURITY DEFINER` function has a fixed `search_path`, no PUBLIC `EXECUTE`, is owned by the NOLOGIN `iotn_definer` role, and returns only the caller-relevant rows.
- T-IAM-020 (Phase 2): successful verifications (login, MFA, re-auth, invitation, password reset) refund the per-IP attempt, so many users behind one IP are never locked by good attempts, while failures still accumulate.
- T-IAM-021 (Phase 2, F-14/P2-11): the committed OpenAPI contract equals the generated one; no response schema exposes a secret field; no route takes a token as a path parameter.

**Organisations**
- T-ORG-001: view.
- T-ORG-002: update permission.
- T-ORG-003: invitation lifecycle (expired / reused / revoked / wrong email).
- T-ORG-004: escalation rules (last admin, self-role, operator invite, platform flag).
- T-ORG-005: membership audit.

**Devices**
- T-DEV-001: register.
- T-DEV-002: duplicate/invalid ids.
- T-DEV-003: scoped CRUD.
- T-DEV-004: lifecycle and last-seen.
- T-DEV-005: metric definitions.
- T-DEV-006: secret shown once, never retrievable; rotation invalidates the old secret at the broker (integration).
- T-DEV-007: invalid transitions rejected and valid ones audited.
- T-DEV-008: the simulator provisions and publishes.
- T-DEV-009: provisioning failure mid-way recovers (broker down).

**Telemetry**
- T-TEL-001: valid publish persists end to end.
- T-TEL-002: payload schema property tests.
- T-TEL-003: broker ACL — no anonymous connect, no publish to another device's topic, no subscribe, no retain.
- T-TEL-004: each quarantine reason (parametrised).
- T-TEL-005: duplicate idempotency (no duplicate points or incidents).
- T-TEL-006: late/out-of-order: stored; latest not regressed; a coalesced `rule_backfill` job is enqueued (including when the target chunk is compressed).
- T-TEL-007: poison message isolated.
- T-TEL-008: event time vs ingestion time persisted.
- T-TEL-009: query bounds (range, points, pagination).
- T-TEL-010: simulator scenarios deterministic under a seed.
- T-TEL-011: backpressure — DB paused gives bounded in-flight and no ack; resume gives no loss below the broker queue limit.
- T-TEL-012: retention/compression/aggregate policies exist with the configured values.

**Broker verification suite (UR-3; gate G-BRK before the ingestion architecture is final)**
Runs against the real pinned Mosquitto image with the production-like config.
- T-BRK-001 authentication:
  - anonymous refused;
  - wrong password refused;
  - client-id ≠ username refused;
  - disabled client refused, and its live session is kicked on `disableClient`;
  - rotated password rejects the old secret.
- T-BRK-002 topic ACLs:
  - a device can publish only to its own two topics;
  - publish to another device's topic is denied, and the message is never delivered to ingest;
  - device subscribe denied;
  - wildcard publish denied;
  - retained publish refused/ignored;
  - `iotn-ingest` cannot publish;
  - `iotn-admin` cannot read telemetry.
- T-BRK-003 persistence:
  - QoS1 messages queued for the ingest persistent session survive a broker restart (persistence file on volume);
  - dynsec state survives restart.
- T-BRK-004 offline delivery:
  - with **all** ingest consumers offline, messages published to the shared subscription are queued and delivered on reconnect;
  - with one of two consumers offline, delivery continues to the other;
  - at `max_queued_messages` the broker's drop behaviour and counters are observed and recorded;
  - unacked messages (manual ack withheld) are redelivered after consumer reconnect.
- T-BRK-005 reconnection:
  - device reconnect with backoff;
  - consumer reconnect resumes the session (no `clean_start`);
  - in-flight limit (Receive Maximum) is honoured;
  - broker restart during a publish burst loses no QoS1 messages acknowledged to devices (or the documented exception is recorded).

**Outbox (conditions of D-3)**
- T-OUT-001 idempotency: a re-run of the same job (simulated crash after side effect, before mark-done) produces no duplicate incident/notification/state change.
- T-OUT-002 retry:
  - backoff schedule is bounded and jittered within limits;
  - lease expiry makes a crashed job claimable;
  - `max_attempts` is respected.
- T-OUT-003 dead-letter:
  - a job is `dead` after max attempts;
  - it is visible via the platform API;
  - requeue is permission-checked and audited;
  - dead jobs are never auto-purged.
- T-OUT-004 backlog monitoring: `iotn_outbox_pending`, `oldest_pending_seconds` and `dead_total` reflect a seeded backlog; alert rule thresholds fire in the Prometheus rule unit test (`promtool test rules`).

**Real-time**
- T-RT-001: latest values via REST.
- T-RT-002: WS handshake auth/origin/subprotocol.
- T-RT-003: cross-tenant subscribe → `not_found`.
- T-RT-004: UI stale/disconnected/reconnecting states (Playwright, with the API/WS made unavailable on purpose).
- T-RT-005: device detail and time-series view (E2E).
- T-RT-006: pushed data comes only from committed rows (NOTIFY payload has ids only; rolled-back tx emits nothing).
- T-RT-007 (UR-2):
  - membership revoked or role downgraded mid-subscription → the subscription is removed within the revalidation interval and no further frames are sent;
  - a session revoked → close `4401`;
  - an org-A socket never receives frames for org-B events even when both orgs' devices update in the same NOTIFY batch.
- T-RT-008 (C-9.3/9.4): missed-event recovery. While the client is disconnected:
  - an incident opens and resolves, and a device goes offline and online;
  - after reconnect, the client's snapshot + `since` feeds surface all four changes exactly once (idempotent by event id);
  - a seq gap triggers recovery;
  - a gap above the bound shows the summary path.
- T-RT-009 (C-9.1): kill the server's LISTEN connection during activity. On recovery every socket on that instance receives `resync_required(server_listener_gap)`, and after resync the client state equals the DB state (no data inferred from NOTIFY).

**Alerts**
- T-ALT-001: rule CRUD permissions.
- T-ALT-002: rule validation.
- T-ALT-003: live state machine — event-time duration, hysteresis dead band, missing data holds state, rule-edit reset (table-driven unit tests).
- T-ALT-004: dedup, occurrences, cooldown.
- T-ALT-005: ack/resolve permissions.
- T-ALT-006: incident transition validation and audit.
- T-ALT-007: notification attempts recorded; bounded retry → dead.
- T-ALT-008: provider failure keeps the incident.
- T-ALT-009: threshold path with no ML component present.
- T-ALT-010 (C-11.1–11.4): webhook SSRF suite. Rejected at save **and** send:
  - `http://` in deployed mode; non-allow-listed port; userinfo;
  - `localhost`/`*.localhost`/`*.internal`;
  - every blocked IPv4/IPv6 range, IPv4-mapped IPv6, NAT64;
  - decimal/octal/hex IP literals;
  - a hostname resolving to any private address among several;
  - DNS rebinding (fake resolver public→private), where the connection goes to the pinned validated IP;
  - 3xx is not followed and is recorded as `redirect_not_followed`;
  - a non-empty allowlist is refused in prod mode.
- T-ALT-011 (C-11.6): signature verifiable with the published snippet; stale timestamp rejected by the reference verifier; during rotation both signatures are present and either verifies; after the overlap only the new one; rotation audited; the secret is never returned after creation/rotation.

- T-ALT-012 (C-10.6): late breach detected:
  - buffered breaching samples flushed after the watermark open a `detected_late` incident with the correct `breach_started_at` (event time) and `opened_at` (detection time);
  - a breach of a `duration` rule spread across late and on-time samples is detected;
  - late samples overlapping an existing incident add `late_breach_confirmed` instead of a new incident;
  - a late breach while another incident is open is recorded on it (`late_breach_detected`);
  - a late breach inside cooldown is attached and counted;
  - late incidents notify with `detected_late: true`.
- T-ALT-013 (C-10.3): idempotent replay:
  - running the same `rule_backfill` twice, or concurrently, creates no duplicate incident (unique `(rule, device, breach_started_at)`);
  - coalesced jobs widen the window instead of multiplying;
  - duplicate samples create no job.
- T-ALT-014 (C-10.1/10.5):
  - connectivity uses ingestion time: a device with a skewed clock still goes stale/offline on schedule;
  - silence holds rule state, creates no incident and does not auto-resolve open incidents;
  - samples older than 7 days are quarantined `too_old` and counted, never silently dropped.
- T-ALT-015 (C-11.5/11.7):
  - connect/TLS/total timeouts are enforced against a slow sink;
  - the response body read is capped;
  - every attempt writes a `notification_attempts` row;
  - channel create/update/rotate/resend/requeue write `audit_events`;
  - the retry schedule is bounded and ends in `dead`.

**Analytics**
- T-AN-001: history read.
- T-AN-002: aggregation correctness against a reference computation, including bucket boundaries and units.
- T-AN-003: cross-tenant on continuous aggregates, summary and export.
- T-AN-004: CSV content and headers; the third concurrent export for an org is refused across two `api` instances (advisory lock, ADR-0015).
- T-AN-005: formula injection neutralised.
- T-AN-006: responses state range, unit, bucket and aggregation.

**Operations**
- T-OPS-001: audit coverage and append-only grants.
- T-OPS-002: `/healthz` vs `/readyz` with DB/broker down.
- T-OPS-003: no secrets in captured logs.
- T-OPS-004: metric catalogue exposed.
- T-OPS-005: migrations upgrade from empty and downgrade, and head check.
- T-OPS-006: backup/restore drill.
- T-OPS-007 (C-4.1/4.2/4.5):
  - running PG and TimescaleDB versions and extension versions equal `infra/versions.lock`;
  - only allow-listed extensions are installed;
  - the TimescaleDB extension update procedure is rehearsed on a populated copy.

- T-OPS-008 (C-12.7): disk guard. Load, measurement and simulator bulk tools refuse to start below the free-disk floor (50 GB) and abort cleanly when the data budget or the floor (40 GB) is crossed. Verified with a simulated low-disk reading.
- T-OPS-009 (C-12.8): retention guard:
  - a migration or CLI call that shortens any retention policy fails unless `--approved-by-user <decision-id>` is given;
  - with the flag, it records an audit event;
  - lengthening needs no flag.

- T-OPS-010 (D-25 C-25.2): every published port in `infra/compose.yaml` binds to `127.0.0.1`; the parser must find at least 5 mappings (no vacuous pass).
- T-OPS-011 (D-25 C-25.3): the vulnerability gate fails locally on unreviewed or expired findings. In non-local mode it requires the explicit list of deployed images, fails if that list is missing or contains a dev-only image (even with zero findings), blocks on any critical/high finding in a deployed image without explicit, unexpired non-local acceptance, and ignores low severities and images not being deployed. SARIF parsing works.

**Engineering**
- T-ENG-001: import-linter contracts (module boundaries; platform pool confinement).

**Non-functional**
- T-NFR-PERF-001: W2 sustained. **Approved non-local environment only** (C-12.7); locally, a scaled variant runs ≤ 15 min / ≤ 5 GB under the disk guard.
- T-NFR-PERF-002: W3 burst. Same rule as PERF-001.
- T-NFR-PERF-003: API p95.
- T-NFR-PERF-004 (C-3.5): outbox throughput and backlog drain under W2 and after a W3 burst; reports jobs/s, oldest-pending age and DB CPU.
- T-NFR-PERF-005 (ADR-0009, = experiment MX-1; C-12.1–12.5): measured bytes/point (uncompressed and compressed), WAL MB/s and compression job duration at W2, compared with the ADR-0009 assumptions.
- T-NFR-UX-001: axe zero serious/critical violations.
- T-NFR-UX-002: keyboard-only journeys.
- T-NFR-UX-003: every major view has loading/empty/error/stale states (component tests).
- T-NFR-PORT-001: clean-clone setup in CI from the README steps only.
- T-UI-SEC-001: CSP header and lint ban on raw HTML injection.

## 5. Gate per phase
Phase exit needs:
- all static checks green;
- all tests mapped to that phase's requirements passing in CI;
- no unexplained skips;
- traceability rows updated with evidence;
- the negative tests listed in MASTER_BUILD_PROMPT §5 present for the phase's area (cross-tenant, privilege escalation, malformed telemetry, duplicates, retry exhaustion, notification failure).

## 6. Evidence format
Each phase report includes:
- exact commands;
- tool versions;
- pass/fail/skip counts;
- the CI run URL or local log excerpt;
- the commit SHA.

Performance results also state hardware, OS, Docker resources and workload profile, and are compared against PRD §5 targets.
