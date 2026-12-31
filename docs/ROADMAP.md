# Roadmap, phase gates and risk register

- **Status:** Proposed (Phase 0). Phase scope follows `PROJECT_PLAN_v1.0_SOURCE.md`. **No calendar estimates** are given (plan §1: "do not invent calendar commitments"); size is shown as relative effort (S/M/L/XL) for sequencing only.

## 1. Phases
| Phase | Scope (summary) | Key requirements | Effort | Entry criteria | Exit evidence |
|---|---|---|---|---|---|
| 0 Discovery & blueprint | this documentation set | all (design) | — | project docs present | **user approval of blueprint + D-items marked user** |
| 1 Foundation | repo layout, **TimescaleDB pin/validation checklist (ADR-0004 C-4.1–4.5)**, uv/npm projects, Compose (postgres, mosquitto, mailpit), migrate service, `/healthz` `/readyz`, structlog, metrics endpoint, CI (lint/type/unit/integration), `.env.example`, init-secrets, import-linter, contracts dir | FR-OPS-002/003/005, NFR-PORT-001, NFR-MAINT-001, NFR-TEST-001 | M | Phase 0 approved ✅ (2026-12-30); Node 24 installed (D-20 ✅ 2026-12-31); repo settings (D-21 ✅ 2026-12-31: ruleset `main-protection` active) | clean-clone CI job green (T-NFR-PORT-001), T-OPS-002/005/007 green, no secrets (push protection on) |
| 2 Identity & tenancy | users, sessions, throttling, invitations, orgs, memberships, roles, RLS roles + policies, audit writer, platform CLI, **admin TOTP MFA (C-6.1)**, login/org-switch UI shell | FR-IAM-*, FR-ORG-*, NFR-SEC-001/003/004/005 | L | Phase 1 exit | T-IAM-* (incl. pooling T-IAM-013, MFA T-IAM-015), T-ORG-* green incl. generated cross-tenant suite |
| 3 Devices | devices, metric definitions, lifecycle FSM, BrokerAdmin + dynsec adapter, credential issue/rotate, reconciler, device UI, simulator provisioning | FR-DEV-* | L | Phase 2 exit | T-DEV-* green; credential never retrievable; **gate G-BRK: T-BRK-001…005 green** (UR-3) |
| 4 Ingestion | MQTT consumer (manual ack, batching), validation, quarantine, idempotent persistence, latest values, outbox runner, simulator profiles & scenarios, connectivity detection | FR-TEL-001..011, NFR-REL-* | XL | Phase 3 exit incl. **G-BRK**; spikes SP-2/SP-3 done; D-12 final decision | T-TEL-*, T-OUT-001…004, T-IAM-014 green incl. DB-outage and backpressure tests |
| 5 Real-time monitoring | WS gateway, LISTEN/NOTIFY wake-up fan-out, **missed-event recovery feeds (C-9.x)**, fleet & device detail, charts, stale/reconnect states, dashboard | FR-RT-*, NFR-UX-* | L | Phase 4 exit | T-RT-* (incl. T-RT-007/008/009), axe + keyboard E2E green |
| 6 Alerts | rules, live state machine, **late-path replay evaluation (C-10.6)**, incidents, dedup/cooldown, channels, **hardened webhook client (C-11.x)**, secret rotation, notification attempts/retry, incident UI | FR-ALT-* | L | Phase 4 exit (5 for UI) | T-ALT-* green incl. notification failure + retry exhaustion |
| 7 Analytics | continuous aggregates, retention policies, series & summary APIs, CSV export, analytics UI | FR-AN-*, FR-TEL-009/012 | M | Phase 4 exit | T-AN-* green; EXPLAIN reviews recorded |
| 8 Hardening | threat-model verification, scaled local load tests + **full-rate W2/W3 only in a separately approved environment (C-12.7)**, resilience, backup/restore drill, prod-like TLS mode, tuning | NFR-PERF-*, FR-OPS-006, NFR-SEC-002 | L | Phases 2–7 exit; **gate G-VULN passes** (`tools/vuln_gate.py --target nonlocal --deploy-images <images being deployed>`, D-25 C-25.3) before any non-local deployment | measured reports incl. T-NFR-PERF-004/005 vs ADR-0009 assumptions; critical findings fixed or user-accepted |
| 9 Release | deployment target decision (approval), runbooks, demo walkthrough, final verification report | all | M | Phase 8 exit + target approval | smoke + critical E2E green in approved target; **release gate: admin MFA enforced in prod mode (C-6.1, T-IAM-015)** |

Phases 5, 6 and 7 can overlap after Phase 4 because they touch different modules. That is the only parallelism planned.

## 2. Phase 1 backlog (ready once Phase 0 is approved)
1. `.gitignore` (Python, Node, `.env*` except `.env.example`, coverage, `dist/`, `node_modules/`, local volumes).
2. `backend/` uv project: FastAPI app factory, settings (Pydantic Settings), structlog with redaction, request-id middleware, error envelope, `/healthz`, `/readyz`, `/metrics` on an internal port, CLI entrypoint `iotnexus {api,ingest,worker,db,dev,admin}` with `ingest`/`worker` stubs that only report readiness. No features.
3. Alembic baseline: roles (`iotn_owner`, `iotn_app`, `iotn_platform`), extensions (`timescaledb`, `citext`), and the RLS catalogue test harness on an empty schema.
4. `infra/compose.yaml`: postgres (pinned timescaledb-pg18), mosquitto (pinned, dynsec enabled, anonymous off, retain off, max packet), mailpit, migrate, api, ingest, worker; healthchecks; 127.0.0.1 ports; `test`/`sim`/`observability` profiles stubbed.
5. `frontend/` Vite React TS strict, ESLint/Prettier/Vitest/Playwright configured; app shell with design tokens and a health page showing real `/readyz` data.
6. `iotnexus dev init-secrets` → `.env`; `.env.example` with fake values.
7. CI workflow: backend lint/type/unit, integration with Compose, frontend lint/type/unit, clean-clone setup job, `pip-audit`, `npm audit` (warn-only on low).
8. Root `README` "Getting started" section (append; the existing pack description is kept).
9. **MX-1 bounded storage measurement** (ADR-0009 §8) after the DB image is pinned; disk guard (T-OPS-008) and retention guard (T-OPS-009) implemented first. Output: ADR-0009 rev. 4 for the user's final D-12 acceptance.

## 3. Spikes (time-boxed, before or early in Phase 4)
| Spike | Question | Decides |
|---|---|---|
| SP-1 → **gate G-BRK** | Broker verification suite T-BRK-001…005 (persistence, offline delivery incl. `$share` with all consumers offline, authentication, topic ACLs, reconnection) against the pinned image. Built as permanent integration tests, not throwaway (UR-3) | the ingestion architecture (ADR-0003 inbound path) is final only after this passes; failure → superseding ADR (R-05) |
| SP-2 | paho-mqtt 2.x vs aiomqtt manual-ack + Receive Maximum in asyncio | MQTT client choice (ADR-0011) |
| SP-3 | Ingest throughput with batching + one NOTIFY per batch on local hardware; **measure bytes/point (uncompressed/compressed), WAL MB/s and late inserts into compressed chunks** | ADR-0003/0007 (R-06); **final D-12 numbers** (ADR-0009 §6) |

## 4. Risk register
| ID | Risk | L | I | Mitigation | Owner phase |
|---|---|---|---|---|---|
| R-01 | Missed tenant filter leaks data | M | Critical | ADR-0005 three layers + generated negative tests + catalogue tests | 2 |
| R-02 | DB/broker credential state drift (dynsec vs DB) | M | M | reconciler, drift metric, backup of dynsec file | 3 |
| R-03 | TimescaleDB licence/packaging constraints limit deployment options | M | M | TelemetryStore abstraction; plain-PG fallback documented | 4/9 |
| R-04 | Postgres as both TSDB and queue becomes the bottleneck | L–M | H | batching, outbox housekeeping, measure in SP-3/Phase 8; escape hatch documented | 4/8 |
| R-05 | Mosquitto shared-subscription persistence semantics differ from assumption | M | H | SP-1 before Phase 4 build; fallback: non-shared single consumer with persistent session + leader election | 4 |
| R-06 | NOTIFY commit serialisation at high rate | M | M | one NOTIFY per batch; Redis pub/sub fallback (needs approval) | 5/8 |
| R-07 | Scope creep toward "feature count" | M | M | PRD deferred list; change control per PROJECT_PLAN §13 | all |
| R-08 | Laptop resources insufficient for W2: measured **99 GB free disk**; W2 steady state needs ≈ 155–290 GB (ADR-0009 §3.5) | **H** | M | **No full W2 load test locally (C-12.7)**: MX-1 bounded storage measurement + scaled ingest runs (≤ 15 min, ≤ 5 GB, disk guard T-OPS-008); full-rate W2/W3 only in a separately approved environment; capacity projected from measured bytes/point | 1/8 |
| R-09 | Public repo leaks secrets | L | Critical | push protection (needs setting), gitignore, fake-only examples, pre-commit scan | 1 |
| R-10 | Node 22.19 host below tooling engines (skills CLI already warns) | H | L | upgrade to Node 24 LTS (D-20) | 1 |
| R-11 | Agent-generated code passes tests but violates design | M | M | import-linter, contract diffs, review checklist per phase, ADR adherence in phase reports | all |
