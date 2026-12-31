# Requirements traceability matrix

- **As of:** Phase 0 (2026-12-30). **No requirement is implemented or verified yet.** Status values: `Designed` (design + planned tests exist) → `Implemented` → `Verified` (test evidence recorded: commit SHA + CI run) · `Deferred` (approved exception) · `Blocked` (dependency).
- **Phase 1 update (2026-12-30):** `Implemented (local evidence)` means the code exists and its tests passed locally on 2026-12-30 (commands and results in PHASE_1_REPORT.md). It is not yet `Verified`, because nothing is committed and no CI run exists.
- **CI update (2026-12-31):** Phase 1 is committed and merged into `main` (merge commit `4d67d8b`). Its tests ran green in GitHub Actions on `0e2d055` (run 52841624183; PHASE_1_REPORT §13). Rows keep their `Implemented` labels until each requirement's evidence is reviewed and promoted to `Verified`.
- **Phase 2 update (2026-12-31):** identity, tenancy and admin MFA rows are `Implemented (local evidence, Phase 2)`: code on branch `phase-2/identity-tenancy-mfa`, tests passing locally (PHASE_2_REPORT). **Promoted to `Verified` on 2026-12-31:** GitHub CI run 52928449720 on `8d969c4` was green, and PR #6 was merged as `a2e8fcd`. Rows marked Partial keep that status until their later-phase tests exist.
- Modules refer to `backend/src/iotnexus/<module>` and `frontend/src/features/<area>` (ENGINEERING_STANDARDS §1). Tests refer to [TEST_STRATEGY.md](TEST_STRATEGY.md) §4.

## Functional requirements
| Req | Design / ADR | Module(s) | Tests | Phase | Status |
|---|---|---|---|---|---|
| FR-IAM-001 | ADR-0006, API_SPEC §3 | identity, api | T-IAM-001 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-002 | ADR-0014, AUTHZ_MODEL §2, DATA_MODEL 3.1 | orgs | T-IAM-002, T-IAM-017 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-003 | ADR-0005, DATA_MODEL §1 | db, all | T-IAM-003 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-004 | ADR-0005 L1 | api (deps), orgs | T-IAM-004 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-005 | ADR-0005, ADR-0007, API_SPEC §4 | all, worker, api.ws, analytics | T-IAM-005-*, T-IAM-012, T-IAM-013, T-IAM-014, T-RT-003, T-RT-007, T-AN-003 | 2→7 | Partial (Phase 2): REST, nested resources, definer functions and connection pooling covered (T-IAM-005-*, T-IAM-012, T-IAM-013); workers, WebSockets and exports follow in Phases 4–7 |
| FR-IAM-006 | ADR-0005, API_SPEC §2 | api | T-IAM-006 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-007 | ADR-0006 | identity | T-IAM-007, T-IAM-015 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-008 | AUTHZ_MODEL §6 | audit | T-IAM-008 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-IAM-009 | ADR-0006, ADR-0015 C-15.1 | identity | T-IAM-009, T-IAM-016 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-ORG-001 | API_SPEC | orgs | T-ORG-001 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-ORG-002 | AUTHZ_MODEL | orgs | T-ORG-002 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-ORG-003 | ADR-0006 onboarding | orgs, identity | T-ORG-003 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-ORG-004 | AUTHZ_MODEL §4, ADR-0014 C-14.4 | orgs | T-ORG-004, T-IAM-017 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-ORG-005 | AUTHZ_MODEL §6 | audit | T-ORG-005 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| FR-DEV-001 | DATA_MODEL 3.2, API_SPEC | devices | T-DEV-001 | 3 | Designed |
| FR-DEV-002 | DATA_MODEL 3.2 constraints | devices | T-DEV-002 | 3 | Designed |
| FR-DEV-003 | API_SPEC | devices | T-DEV-003, T-IAM-005-* (devices) | 3 | Designed |
| FR-DEV-004 | DATA_MODEL 3.2, PRD §5 freshness | devices, worker | T-DEV-004 | 3/4 | Designed |
| FR-DEV-005 | DATA_MODEL metric_definitions | devices | T-DEV-005 | 3 | Designed |
| FR-DEV-006 | ADR-0002 | devices (BrokerAdmin) | T-DEV-006, T-DEV-009 | 3 | Designed |
| FR-DEV-007 | DATA_MODEL lifecycle FSM | devices, audit | T-DEV-007 | 3 | Designed |
| FR-DEV-008 | ADR-0011, MQTT_CONTRACT | simulator | T-DEV-008 | 3/4 | Designed |
| FR-TEL-001 | ADR-0002, MQTT_CONTRACT §1–2 | ingest | T-TEL-001 | 4 | Designed |
| FR-TEL-002 | MQTT_CONTRACT §2–3 | telemetry (contract models) | T-TEL-002 | 4 | Designed |
| FR-TEL-003 | ADR-0002 | broker config, devices | T-TEL-003, T-BRK-001, T-BRK-002 | 4 | Designed |
| FR-TEL-004 | MQTT_CONTRACT §5 | ingest, telemetry | T-TEL-004, T-TEL-007 | 4 | Designed |
| FR-TEL-005 | ADR-0012, MQTT_CONTRACT §6, DATA_MODEL 3.3 | ingest | T-TEL-005 | 4 | Designed |
| FR-TEL-006 | MQTT_CONTRACT §6, ADR-0008, ADR-0008 §3.2/§3.4 | ingest, alerts | T-TEL-006, T-ALT-012, T-ALT-014 | 4/6 | Designed |
| FR-TEL-007 | ADR-0003 | ingest, worker | T-TEL-007, T-OUT-002, T-OUT-003, T-ALT-007 | 4 | Designed |
| FR-TEL-008 | DATA_MODEL 3.3 | telemetry | T-TEL-008 | 4 | Designed |
| FR-TEL-009 | ADR-0009 routing, API_SPEC | analytics | T-TEL-009 | 4/7 | Designed |
| FR-TEL-010 | ADR-0011, PRD journeys | simulator | T-TEL-010 | 4 | Designed |
| FR-TEL-011 | ADR-0003, MQTT_CONTRACT §7 | ingest | T-TEL-011, T-BRK-004, T-BRK-005 | 4 | Designed |
| FR-TEL-012 | ADR-0009, ADR-0009 C-12.8 | telemetry (migrations) | T-TEL-012, T-NFR-PERF-005, T-OPS-009 | 7 | Designed (D-12 pending approval) |
| FR-RT-001 | API_SPEC latest | devices, telemetry | T-RT-001 | 5 | Designed |
| FR-RT-002 | ADR-0007, WEBSOCKET_CONTRACT §1 | api.ws | T-RT-002 | 5 | Designed |
| FR-RT-003 | WEBSOCKET_CONTRACT §3 | api.ws | T-RT-003 | 5 | Designed |
| FR-RT-004 | WEBSOCKET_CONTRACT §5, ENG_STANDARDS §3, ADR-0007 C-9.3 | frontend | T-RT-004, T-NFR-UX-003, T-RT-008 | 5 | Designed |
| FR-RT-005 | PRD §3 | frontend | T-RT-005 | 5 | Designed |
| FR-RT-006 | ADR-0007, ADR-0007 C-9.1/9.2 | api.ws, ingest | T-RT-006, T-RT-009 | 5 | Designed |
| FR-ALT-001 | ADR-0008, API_SPEC | alerts | T-ALT-001 | 6 | Designed |
| FR-ALT-002 | ADR-0008 rule model | alerts | T-ALT-002 | 6 | Designed |
| FR-ALT-003 | ADR-0008 evaluation, ADR-0008 §3 | alerts | T-ALT-003, T-ALT-012, T-ALT-014 | 6 | Designed |
| FR-ALT-004 | ADR-0008 dedup | alerts | T-ALT-004, T-TEL-005, T-ALT-013 | 6 | Designed |
| FR-ALT-005 | AUTHZ_MODEL | alerts | T-ALT-005 | 6 | Designed |
| FR-ALT-006 | ADR-0008 lifecycle | alerts, audit | T-ALT-006 | 6 | Designed |
| FR-ALT-007 | ADR-0013, C-11.x | notifications, worker | T-ALT-007, T-ALT-010, T-ALT-011, T-ALT-015 | 6 | Designed |
| FR-ALT-008 | ADR-0013 (same-tx enqueue) | alerts, notifications | T-ALT-008 | 6 | Designed |
| FR-ALT-009 | ADR-0008, PRD deferred list | alerts (RuleEvaluator seam) | T-ALT-009 | 6 | Designed (ML deferred) |
| FR-AN-001 | API_SPEC | analytics | T-AN-001 | 7 | Designed |
| FR-AN-002 | ADR-0009 rollups | analytics | T-AN-002 | 7 | Designed |
| FR-AN-003 | ADR-0005, ADR-0009 bounds | analytics | T-AN-003, T-TEL-009 | 7 | Designed |
| FR-AN-004 | API_SPEC §4 | analytics | T-AN-004, T-NFR-PERF-005 | 7 | Designed |
| FR-AN-005 | API_SPEC §4, THREAT TH-08 | analytics, audit | T-AN-005, T-AN-003 | 7 | Designed |
| FR-AN-006 | ADR-0009, PRD §3 | analytics, frontend | T-AN-006 | 7 | Designed |
| FR-OPS-001 | AUTHZ_MODEL §6 | audit | T-OPS-001 | 2→ | Designed |
| FR-OPS-002 | ADR-0010 | ops | T-OPS-002 | 1 | Implemented (local evidence, Phase 1); frontend health page shows live `/readyz` (unit + E2E) |
| FR-OPS-003 | ADR-0010 logs | ops (logging) | T-OPS-003 | 1 | Implemented (local evidence, Phase 1) |
| FR-OPS-004 | ARCHITECTURE §9 | ops (metrics) | T-OPS-004 | 1→8 | Partial: HTTP metrics + internal endpoint (Phase 1); ingest/outbox/WS metrics in their phases |
| FR-OPS-005 | DATA_MODEL §6, DEPLOYMENT §4 | db/migrations | T-OPS-005 | 1 | Implemented (local evidence, Phase 1) |
| FR-OPS-006 | DEPLOYMENT §5 | ops | T-OPS-006 | 8 (local), 9 (target) | Designed; **target part Blocked** on Phase 9 target decision |

## Non-functional requirements
| Req | Design / ADR | Tests / evidence | Phase | Status |
|---|---|---|---|---|
| NFR-SEC-001 | AUTHZ_MODEL §1 | T-IAM-010, T-IAM-005-* | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| NFR-SEC-002 | ADR-0002, ADR-0010, DEPLOYMENT §3 | prod-mode startup checks; TLS config test | 8/9 | Designed |
| NFR-SEC-003 | ADR-0006 (Argon2id) | unit test on hash params | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| NFR-SEC-004 | ADR-0006, API_SPEC, ADR-0013 C-11.1–11.4 | T-IAM-011, T-UI-SEC-001, T-AN-005 | 2→7, T-ALT-010 | Partial (Phase 2): input validation, secure cookies, session-bound CSRF and Origin checks (T-IAM-011); CSP and CSV rules follow |
| NFR-SEC-005 | ADR-0005 | T-IAM-003/004/005/012 | 2 | Verified (Phase 2: CI run 52928449720 on `8d969c4`, merged `a2e8fcd`) |
| NFR-REL-001 | ADR-0003, ADR-0008 | T-TEL-011, T-ALT-007, resilience suite | 4/6/8 | Designed |
| NFR-REL-002 | ADR-0003, MQTT_CONTRACT §6 | T-TEL-005/006/007 | 4 | Designed |
| NFR-PERF-001 | PRD §5, ADR-0009 workloads, ADR-0009 C-12.7 | T-NFR-PERF-001..003 | 8, T-OPS-008 | Designed (**workload approval pending**) |
| NFR-PERF-002 | DATA_MODEL §4, ADR-0009 | EXPLAIN reviews, T-TEL-009 | 4/7/8 | Designed |
| NFR-SCALE-001 | ADR-0001 | process-role separation in Compose | 1 | Implemented (local evidence, Phase 1) |
| NFR-OBS-001 | ARCHITECTURE §9, ADR-0010 | T-OPS-003/004 | 1→8 | Designed |
| NFR-UX-001 | ENG_STANDARDS §3 | T-NFR-UX-001/002 | 5→7 | Partial: jsx-a11y lint (strict) in CI; axe check on the health page; landmarks and skip link (Phase 1 shell). Keyboard-only E2E and full WCAG review in Phases 5–7 |
| NFR-UX-002 | ENG_STANDARDS §3 | T-NFR-UX-003 | 5→7 | Partial: shared `DataState` (loading, error + retry, empty, stale, success) used by the health page; unit-tested. Other views later |
| NFR-MAINT-001 | ADR-0001, API_SPEC, contracts/ | T-ENG-001, contract diff | 1 | Partial: module contracts enforced (T-ENG-001); OpenAPI/MQTT contract files later |
| NFR-TEST-001 | TEST_STRATEGY | CI | 1→ | Partial: backend + frontend CI jobs written and green locally and on GitHub Actions (run 52841624183 on `0e2d055`; all three required checks passed) |
| NFR-PORT-001 | DEPLOYMENT §2 | T-NFR-PORT-001 | 1 | Implemented (local evidence, Phase 1) (backend clean-setup check); frontend `npm ci` + build verified locally and in GitHub CI (run 52841624183 on `0e2d055`) |

## User-added requirements and acceptance conditions (Phase 0 reviews, 2026-12-30)
Source of truth for these ids: SRS §4.9.
| Id | Requirement (user's words, condensed) | Design / ADR | Tests / evidence | Phase | Status |
|---|---|---|---|---|---|
| UR-1 | Preserve tenant isolation as a critical security requirement throughout development | ADR-0005 acceptance note; ENGINEERING_STANDARDS DoD item 3; any cross-tenant defect is release-blocking | every phase gate (TEST_STRATEGY §5) | all | Designed |
| UR-2 | Negative security tests for cross-tenant access, background workers, WebSockets, exports and DB connection pooling | ADR-0005 | T-IAM-005-*, T-IAM-014, T-RT-003, T-RT-007, T-AN-003, T-IAM-013 | 2→7 | Partial (Phase 2): cross-tenant REST suite and pooling tests done (T-IAM-005-*, T-IAM-013); workers, WebSockets and exports follow |
| UR-3 | Test Mosquitto persistence, offline delivery, authentication, topic ACLs and reconnection before finalising the ingestion architecture | ADR-0002 acceptance note; ROADMAP gate G-BRK | T-BRK-001…005 | 3→4 (gate) | Designed |
| UR-4 | No Kafka, Redis or other infrastructure without a demonstrated requirement | ADR-0003 migration triggers, ADR-0007 trigger, ADR-0015 | DECISION_LOG review per phase | all | Designed |
| UR-5 | Keep all architecture decisions documented in ADRs | adr/ index (ADR-0012…0015 added for decisions previously only in other docs) | doc consistency check | all | Designed |
| UR-6 (C-6.1) | Mandatory MFA for platform and organisation administrators before production release | ADR-0006 condition | T-IAM-015 | 2 (build), 9 (release gate) | Verified (Phase 2, CI run 52928449720): enforced for every admin session (T-IAM-015); release gate remains Phase 9 |
| C-3.1…3.6 | Outbox: idempotency, retry, dead-letter, backlog monitoring, load testing, documented migration path | ADR-0003 conditions + migration path | T-OUT-001…004, T-NFR-PERF-004 | 4, 8 | Designed |
| C-4.1…4.6 | TimescaleDB: pin and validate versions, extensions, licensing, images, migration procedures | ADR-0004 checklist | T-OPS-005, T-OPS-006, T-OPS-007, Phase 1 report | 1, 8 | Partial: C-4.1/4.2/4.3/4.4 done; C-4.5 done (migrations tested; extension update 2.32.2 → 2.32.3 rehearsed on populated synthetic data 2026-12-31, measurements/C-4.5-extension-update.md); C-4.6 in Phase 8 |
| C-9.1–C-9.4 | NOTIFY as wake-up signal only; REST/DB authoritative; reconnection, resubscription, missed-event recovery with authorisation; no lost critical updates | ADR-0007 conditions + recovery protocol; WEBSOCKET_CONTRACT §4a; API_SPEC change feeds | T-RT-002, T-RT-003, T-RT-006, T-RT-007, T-RT-008, T-RT-009 | 5 | Designed |
| C-10.1–C-10.7 | Event vs ingestion time; max lateness 7 d; duplicates; recovery/hysteresis; stale/offline; late telemetry never silently misses incidents; limitations L-1…L-8 and future F-1…F-6 documented | ADR-0008 rev. 2 §3, §5, §6; MQTT_CONTRACT §6 | T-ALT-003, T-ALT-012, T-ALT-013, T-ALT-014, T-TEL-006 | 4/6 | Designed |
| C-11.1–C-11.7 | Webhook SSRF protection, private-IP/localhost blocking, DNS rebinding protection, redirect validation, timeouts, signatures + secret rotation, bounded retries + delivery audit | ADR-0013 control table | T-ALT-007, T-ALT-010, T-ALT-011, T-ALT-015 | 6 | Designed |
| C-12.1–C-12.6 | Retention defaults provisional until MX-1 measures bytes/point, compression, rollups, projections, backup/recovery; ops implications documented | ADR-0009 §8 (MX-1) → rev. 4 | T-NFR-PERF-005, T-OPS-006 | 1 (MX-1) | Implemented (local evidence): MX-1/MX-1b run 2026-12-30; **D-12 accepted (final)** |
| C-12.7 | No full W2 load testing on the user's local machine | ADR-0009 §3.5, TEST_STRATEGY §2 | T-OPS-008 | 1→8 | Implemented (local evidence, Phase 1) (disk guard T-OPS-008) |
| C-12.8 | Destructive retention reduction / permanent data deletion needs explicit user approval | ADR-0009 §5 retention guard; CLAUDE.md approval list | T-OPS-009 | 7 | Implemented (local evidence, Phase 1) (retention guard T-OPS-009; audit sink is log-based until Phase 2) |
| C-12.9–C-12.10 | Measured evidence kept in ADR-0009; production capacity planning includes backups, WAL, indexes and headroom | ADR-0009 §9 + conditions table; MX-1.md | Phase 9 sizing review | 9 | Designed |
| C-25.1–C-25.4 | Local-dev-only CVE exception; localhost-only exposure; mandatory G-VULN gate before non-local deployment; re-scan triggers | security/VULNERABILITY_REVIEW_D25.md, DEPLOYMENT_STRATEGY §1, `ops/vuln_gate.py` | T-OPS-010, T-OPS-011, gate run 2026-12-30 (local PASS, non-local FAIL as intended) | 1 → 8 | Implemented (local evidence); **D-25 accepted for local development only** (2026-12-30); backend Perl remediated |
| C-14.1–C-14.4 | Fixed roles; SRS/PRP/AUTHZ/traceability consistent; complete matrix; extensible to DB-backed roles | ADR-0014; SRS §3/§6 amendments; PRP Phase 0 decisions; AUTHZ_MODEL §2–§4 | T-IAM-010, T-IAM-017 | 2 | Designed (docs consistent as of 2026-12-30) |
| C-15.1–C-15.2 | Shared enforcement of auth throttling and security-critical limits across instances; approximate general limit documented and unable to weaken them | ADR-0015 classification table | T-IAM-009, T-IAM-016, T-AN-004 | 2 | Designed |

## SRS §7 acceptance scenarios
| AS | Covered by |
|---|---|
| 1 Cross-tenant denial (read/update/delete/export/subscribe) | T-IAM-005-*, T-AN-003, T-RT-003 |
| 2 Valid device publish persisted | T-TEL-001, T-DEV-006 |
| 3 Duplicates not duplicated | T-TEL-005, T-ALT-004 |
| 4 Malformed quarantined and observable | T-TEL-004, T-OPS-004 |
| 5 Device detail latest + history with units/timestamps | T-RT-005, T-AN-006 |
| 6 Threshold → incident, dedup | T-ALT-003, T-ALT-004 |
| 7 Operator cannot edit rules/members | T-ALT-001, T-ORG-004 |
| 8 Notification failure keeps incident | T-ALT-008 |
| 9 CSV only authorised data, safe strings | T-AN-003, T-AN-005 |
| 10 Clean checkout runs env + tests | T-NFR-PORT-001 |
