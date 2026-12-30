# Phase 0 approval summary — IoT Nexus 2.0

- **Date:** 2026-12-30 · **State:** **Phase 0 CLOSED.** The user signed off on 2026-12-30, approving interpretations I-1…I-4 and conditions SO-1…SO-5 (DECISION_LOG § "Phase 0 sign-off"). Phase 1 is authorised, starting with the execution plan. The routine decisions D-1, D-17/18, D-19 and D-23/24 were accepted at sign-off.
- **Prerequisites (verified 2026-12-30):** D-20 Node 24 **incomplete** (v22.19.0 installed); D-21 **partial** (secret scanning and push protection on; `main` branch protection **missing**).
- **Repository state:** all Phase 0 documents are **uncommitted** in the working tree. Nothing has been pushed, and no PR has been opened (user instruction).

## 1. Decision register
| ID | Decision | ADR | Status | Conditions |
|---|---|---|---|---|
| D-1 | Modular monolith; `api` / `ingest` / `worker` processes from one image | 0001 | Proposed (routine) | resolved by sign-off |
| D-2 | Mosquitto 2 + Dynamic Security, per-device credentials and ACLs | 0002 | **Approved** | ingestion architecture final only after gate G-BRK (UR-3) |
| D-3 | PostgreSQL transactional outbox; no Kafka/Redpanda initially | 0003 | **Approved with conditions** | C-3.1–C-3.6 (idempotency, retry, dead-letter, backlog monitoring, load testing, migration path) |
| D-4 | PostgreSQL 18 + TimescaleDB 2.32 | 0004 | **Approved with conditions** | C-4.1–C-4.6 (versions, extensions, licensing, images, migrations, restore) |
| D-5 | Three-layer tenant isolation (app authz, composite FKs, FORCE RLS) | 0005 | **Approved** | UR-1, UR-2 |
| D-6 / D-7 | Server-side sessions; invite-only onboarding; CLI-created platform admin | 0006 | **Approved with conditions** | C-6.1 / UR-6: admin MFA before production (built in Phase 2) |
| D-8 | Platform admins have no implicit tenant-data access | 0005, 0014 | **Approved** | — |
| D-9 | WebSocket + LISTEN/NOTIFY wake-ups; REST/DB authoritative | 0007 | **Approved with conditions** | C-9.1–C-9.4 (wake-up only, authoritative DB, recovery protocol, no lost critical updates) |
| D-10 | Event-time alert evaluation: live state machine + replay-based late path | 0008 rev. 2 | **Approved with conditions** | C-10.1–C-10.7 (incl. late telemetry never silently missed; limitations L-1…L-8; future F-1…F-6) |
| D-11 | In-app + SMTP email + signed webhooks via outbox | 0013 | **Approved with conditions** | C-11.1–C-11.7 mandatory webhook controls |
| D-12 | Retention 30 d / 180 d / 2 y; storage design V-1…V-6; workloads W1/W2/W3 | 0009 rev. 3 | **Approved provisionally** | C-12.1–C-12.6 via MX-1 → rev. 4 for final acceptance; C-12.7 no full W2 locally; C-12.8 deletion/reduction needs approval |
| D-13 | Production target deferred to Phase 9; portability preserved | 0010 | **Approved** | portability obligations in ADR-0010 |
| D-14 | Four fixed roles, complete permission catalogue, extensible to DB-backed roles | 0014 | **Approved with conditions** | C-14.1–C-14.4 (SRS/PRP amended; catalogue in AUTHZ_MODEL §2) |
| D-15 | No Redis; shared Postgres enforcement of security-critical limits | 0015 | **Approved with conditions** | C-15.1–C-15.2 |
| D-16 | ML anomaly detection deferred | 0008 §7 | **Approved** | — |
| D-17 / D-18 | Idempotency key `(device, metric, event_time)`; device-only topics | 0012 | Proposed (routine) | resolved by sign-off |
| D-19 | Toolchain (Python 3.13/uv/FastAPI/SQLAlchemy/Alembic/paho; React/TS/Vite/TanStack Query/ECharts/npm/Playwright) | 0011 | Proposed (routine) | resolved by sign-off |
| D-20 | Node.js 24 LTS on the host | 0011 | **User action** | Phase 1 entry criterion |
| D-21 | GitHub secret scanning, push protection, `main` protection | 0011 | **User action** | Phase 1 entry criterion |
| D-22 | Skills: find-skills installed for Claude Code; no others | SKILLS_REGISTRY | find-skills done; others none | optional: Timescale's official skills (vendor-published, Apache-2.0) |
| D-23 / D-24 | Docs layout; every architecture decision has an ADR | adr/README | Proposed (routine) | resolved by sign-off |

## 2. Requirements and traceability
| Set | Count | Traced | Notes |
|---|---|---|---|
| Original SRS FR/NFR | **77** | 77/77 | texts unchanged; verified by the checker (count = 77) |
| Added in Phase 0 reviews (SRS §4.9) | 14 ids: UR-1…UR-6 + 8 condition groups (C-3, C-4, C-9, C-10, C-11, C-12, C-14, C-15) | 14/14 | C-6.1 is UR-6 |
| Planned test ids | 102 defined, all references resolve | — | new in round 2: T-IAM-016/017, T-RT-008/009, T-ALT-012…015, T-OPS-008/009 |
| SRS §7 acceptance scenarios | 10 | 10/10 | unchanged mapping |

## 3. Inconsistencies resolved in round 2
| # | Conflict | Resolution |
|---|---|---|
| R2-1 | SRS §6 "Role / Permission" entity vs fixed roles in code (C-14.1) | SRS §6 amended in place (dated note); SRS §3 points to the catalogue; PRP updated; ADR-0014 conditions |
| R2-2 | Round-1 D-10 statement "late events never raise alerts" vs C-10.6 | ADR-0008 rev. 2 adds the replay-based late path; MQTT_CONTRACT, ARCHITECTURE failure table, DATA_MODEL and TEST_STRATEGY updated; the round-2 review doc carries a "superseded" banner |
| R2-3 | Plan to run 2 h W2 load locally vs C-12.7 | ADR-0009 §3.5/§6/§8, ROADMAP R-08 and Phase 8, TEST_STRATEGY PERF tests, PRD target, review-doc banner |
| R2-4 | "Approximate rate limiting" vs C-15.1 shared security-critical enforcement | ADR-0015 classification table; API_SPEC; THREAT_MODEL TH-01; T-IAM-016 |
| R2-5 | Matrix granularity: combined rows ("issue / rotate") and no endpoint mapping | AUTHZ_MODEL §2.1 has one permission per row, endpoints mapped, totals computed and checked; API_SPEC permissions all in the catalogue |
| R2-6 | `ARCHITECTURE_v1.0_SOURCE.md` still presents EMQX/Redpanda/Redis as candidates | dated status banner: the ADRs govern; original text kept as history |
| R2-7 | SRS §9 "open decisions" all still open | each annotated with its decision and ADR status |
| R2-8 | MFA scope wording: "admin-scoped permissions" (ADR-0006) vs session-level enforcement | ADR-0006 and AUTHZ_MODEL §2.3 aligned: an admin's whole session is `mfa_pending` until TOTP succeeds (stricter) |
| R2-9 | docs/README said the root specs "are not edited" | corrected to state which root files were amended, and how |

## 4. Validation evidence (commands actually run)
`python backend/tools/check_docs.py .` (from the repository root; also run in CI) → **ALL CHECKS PASSED**:
- 77/77 SRS requirements traced and the requirement count is exactly 77;
- 102 test ids defined, 98 referenced, 0 undefined;
- all relative links resolve; all 15 ADRs exist;
- 14 SRS §4.9 ids traced;
- AUTHZ totals 24/17/10/7 computed = stated;
- 24 API_SPEC permissions, all in the catalogue;
- DECISION_LOG states agree with ADR statuses for D-2…D-15;
- no stale statements outside superseded records.

**Mutation test of the checker** (on a scratch copy; the repository was not modified): four planted errors were all reported:
- an ADR status that disagrees with the decision log;
- wrong permission totals;
- an unknown API permission;
- a reintroduced stale late-alert sentence in MQTT_CONTRACT.

Earlier runs found and fixed:
- a miscounted permission total (19/12/10 → 17/10/7);
- two stale W2 statements (ROADMAP R-08, review doc).

**Not run:** no application code exists, so no build, lint or test runs. None are claimed.

## 5. Phase 0 exit criteria (PROJECT_PLAN §2)
| Criterion | Status |
|---|---|
| Requirements are testable and traceable | **Met.** 77 + 14 traced to design, module and planned tests |
| High-impact architecture decisions are approved | **Met**, with D-12 provisional by your design: its final acceptance is scheduled as MX-1 in Phase 1 |
| Security boundaries are documented | **Met.** THREAT_MODEL, ADR-0005/0006/0013/0015, AUTHZ_MODEL |
| No unresolved blocker prevents Phase 1 foundation work | **Met**, subject to your two user actions (D-20 Node 24, D-21 GitHub settings), which are Phase 1 entry criteria |

## 6. Interpretations: **approved by the user at sign-off** (I-1…I-4)
The user approved all four, adding safeguards: I-1 never extends to real or production data; I-2 has a strict 15 min / 5 GB cap and a mandatory 40 GB floor; I-3 validates destinations and DNS. My original wording follows.
1. **C-12.8 scope:** "permanent data deletion" excludes:
   - (a) ephemeral databases that automated tests create and destroy;
   - (b) the MX-1 experiment's own synthetic scratch database, destroyed at the end of the experiment.

   Everything else needs your explicit approval: the local dev volume, any shared environment, and any retention reduction.
2. **C-12.7 scope:** "no full W2 load testing locally" still allows:
   - MX-1, a bulk-loaded storage measurement (not an ingest load test);
   - scaled ingest tests capped at **15 min and 5 GB**, behind an automatic disk guard.

   Full-rate W2/W3 runs happen only in an environment you approve separately, which may carry a cost.
3. **Redirect validation (C-11.4)** is implemented as **never following redirects**: a 3xx counts as a failed delivery. That is stricter than validating each hop.
4. **Admin MFA (C-6.1)** applies to the **whole session** of any platform or org admin, not only admin-only actions. This is stricter than your condition.

## 7. If you authorise Phase 1
- **Entry criteria:**
  - Phase 0 sign-off;
  - Node 24 LTS installed (D-20);
  - GitHub settings configured (D-21).
- **Scope** (ROADMAP §2):
  - repository foundation, Compose stack, CI;
  - TimescaleDB pin/validation checklist (C-4.1–C-4.5);
  - disk guard (T-OPS-008) and retention guard (T-OPS-009);
  - **MX-1**, producing ADR-0009 rev. 4 for your final D-12 acceptance.
- **Commits:** Phase 0 docs committed on a branch with a PR only when you say so.
- **Model:** Sonnet for the Phase 1 scaffolding. Opus for MX-1 analysis, Phase 2 (tenant isolation, MFA) and Phase 4 (ingestion, gate G-BRK).
