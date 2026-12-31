# Decision log

Every product, architecture and process decision, with its approval status.

- **Approval** means: `user` = consequential, needs the user's explicit approval (CLAUDE.md); `routine` = engineering choice, accepted when the Phase 0 blueprint as a whole is approved.
- **State**: `Approved` · `Approved with conditions` (conditions listed and tracked in TRACEABILITY) · `Proposed` (not yet decided) · `Under review` (user asked for the full analysis before deciding) · `User action` (the user performs it) · `Rejected` · `Superseded`.

**Review rounds 1 and 2:** the user's decisions of 2026-12-30 are recorded below. Nothing was committed or pushed (user instruction).

| ID | Decision | Ref | Approval | State | Conditions / notes |
|---|---|---|---|---|---|
| D-1 | Modular monolith, 3 process roles (`api`, `ingest`, `worker`) from one image | ADR-0001 | routine | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-2 | **Mosquitto 2 + Dynamic Security** as the initial broker (EMQX 5.9+ BSL licence restricts SaaS use) | ADR-0002 | user | **Approved** 2026-12-30 | ingestion architecture final only after gate G-BRK (UR-3) |
| D-3 | **PostgreSQL transactional outbox**, no Kafka/Redpanda initially | ADR-0003 | user | **Approved with conditions** 2026-12-30 | C-3.1 idempotency · C-3.2 retry · C-3.3 dead-letter processing · C-3.4 backlog monitoring · C-3.5 load testing · C-3.6 documented migration path (written in ADR-0003) |
| D-4 | **PostgreSQL 18 + TimescaleDB 2.32** | ADR-0004 | user | **Approved with conditions** 2026-12-30 | C-4.1 versions · C-4.2 extensions · C-4.3 licensing · C-4.4 images · C-4.5 migration procedures · C-4.6 backup of hypertables (checklist in ADR-0004) |
| D-5 | **Three-layer tenant isolation**: app authorisation + tenant-aware composite FKs + FORCE RLS | ADR-0005 | user | **Approved** 2026-12-30 | UR-1, UR-2 recorded as acceptance notes |
| D-6 | **Server-side opaque sessions** (cookie), no JWT, no Keycloak | ADR-0006 | user | **Approved with conditions** 2026-12-30 | C-6.1: **mandatory MFA for platform and org admins before production release** (built in Phase 2, release gate in Phase 9) |
| D-7 | **Invite-only onboarding**; first platform admin via CLI | ADR-0006 | user | **Approved with conditions** 2026-12-30 | as D-6 |
| D-8 | Platform admin has **no implicit access** to tenant data | ADR-0005, ADR-0014 | user | **Approved** 2026-12-30 | — |
| D-9 | WebSocket + LISTEN/NOTIFY (wake-up signals only); REST/DB authoritative; durable missed-event recovery feeds | ADR-0007 | user | **Approved with conditions** 2026-12-30 | C-9.1–C-9.4 |
| D-10 | Alert evaluation: event-time live state machine + replay-based late path; duration, hysteresis, cooldown; one open incident per rule×device | ADR-0008 (rev. 2) | user | **Approved with conditions** 2026-12-30 | C-10.1–C-10.7; rev. 2 replaces "late events not evaluated" with the late path (C-10.6) |
| D-11 | Notifications: in-app + SMTP email + signed webhook; outbox delivery; no paid provider | ADR-0013 | user | **Approved with conditions** 2026-12-30 | mandatory webhook controls C-11.1–C-11.7 |
| D-12 | Retention defaults raw 30 d / 1-min 180 d / 1-h 2 y; storage design V-1…V-8; workload profiles W1/W2/W3 | ADR-0009 (rev. 4) | user | **Approved (final)** 2026-12-30 | MX-1 completed (measurements/MX-1.md): ≈ 215–261 GB at W2 with headroom. C-12.7 (no full W2 locally), C-12.8 (no shortening/permanent deletion without explicit approval), C-12.9 (measured evidence kept in ADR), C-12.10 (production sizing includes backups, WAL, indexes and headroom) stay in force |
| D-13 | Defer the production deployment target to Phase 9, preserving portability | ADR-0010 | user | **Approved** 2026-12-30 | portability obligations listed in ADR-0010 |
| D-14 | Four fixed roles in code with complete permission catalogue; extensible to DB-backed roles | ADR-0014, AUTHZ_MODEL | user | **Approved with conditions** 2026-12-30 | C-14.1–C-14.4; SRS §3/§6 and PRP amended |
| D-15 | No Redis; Postgres-shared enforcement of auth throttling and security-critical limits; approximate per-instance general limit | ADR-0015 | user | **Approved with conditions** 2026-12-30 | C-15.1–C-15.2 |
| D-16 | **Defer ML anomaly detection** until reliable telemetry and baseline evaluation exist | ADR-0008 §Anomaly | user | **Approved** 2026-12-30 | — |
| D-17 | Idempotency key = (device, metric, event_time); `msg_id` for tracing only; message-atomic validation | ADR-0012 | routine | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-18 | Topic carries device id only; tenant derived server-side | ADR-0012 | routine | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-19 | Toolchain: Python 3.13 + uv, FastAPI, SQLAlchemy 2 + psycopg 3 + Alembic, paho-mqtt; React + TS + Vite, TanStack Query, ECharts, npm, Playwright | ADR-0011 | routine | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-20 | Host Node.js upgrade 22.19 → 24 LTS | ADR-0011 | user | **User action: DONE** (user installed Node.js 24; verified 2026-12-31 from the execution environment: node v24.24.0, npm 11.21.3 at `C:\Program Files\nodejs`) | Phase 1 entry criterion met |
| D-21 | Enable GitHub secret scanning, push protection and `main` branch protection | ADR-0011 | user | **User action: DONE** (verified 2026-12-30: secret scanning ✅, push protection ✅; 2026-12-31: ruleset `main-protection` active, requiring PRs and the three CI checks, blocking deletion and force-push) | Phase 1 entry criterion; required before the first push |
| D-22 | No additional third-party skills now; find-skills installed for Claude Code (user-instructed) | SKILLS_REGISTRY | user for any further install | find-skills: Done · others: Proposed (none) | optional later: `timescale/pg-aiguide` skills (D-4 now approved) |
| D-23 | Docs layout: Phase 0 outputs in `docs/` + `docs/adr/` + `docs/engineering/SKILLS_REGISTRY.md`; root specs untouched | docs/README.md | routine | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-24 | Every architecture decision has an ADR; ADR-0008 split (notifications → ADR-0013); ADR-0012/0014/0015 added | adr/README.md | routine (implements UR-5) | **Approved** 2026-12-30 (Phase 0 sign-off) | — |
| D-25 | Local-development-only exception for known CVEs in the pinned third-party images (TimescaleDB 5C/54H, Mosquitto 0C/20H, Mailpit 0C/1H). Backend `perl` (2C/1H) **remediated** by force-removing perl-base (backend now 0C/0H) | [security/VULNERABILITY_REVIEW_D25.md](security/VULNERABILITY_REVIEW_D25.md), THREAT_MODEL RR-08 | user | **Approved: local development only** (user, 2026-12-30, after reviewing the evidence) | C-25.1 local development only. C-25.2 all services bound to 127.0.0.1 (verified; T-OPS-010). C-25.3 mandatory gate G-VULN (`tools/vuln_gate.py --target nonlocal --deploy-images <images being deployed>`, T-OPS-011) before any deployment off this machine: remediate, or get explicit per-CVE non-local re-acceptance. C-25.4 re-scan on every image change, every phase gate and before the 2027-03-31 expiry |
| D-26 | Phase 1 (foundation) sign-off | [PHASE_1_REPORT.md](PHASE_1_REPORT.md) §8, §10, §13 | user | **Approved** 2026-12-31 (user: "Sign off Phase 1") | Evidence: CI green on `0e2d055` (run 52841624183); PR #1 merged as `4d67d8b`; docs PR #4 merged as `6175338`. Phase 2 stays on hold until the user explicitly authorises it |
| D-27 | S-1: cross-org membership lookup through narrow `SECURITY DEFINER` functions (one user's memberships; one membership), not an extra RLS policy | PHASE_2_PLAN §4, ADR-0005 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | P2-4 |
| D-28 | S-2: org-less audit events: `iotn_app` may only INSERT rows with `organization_id IS NULL` (insert-only RLS policy); read only via the platform pool; no app UPDATE/DELETE | PHASE_2_PLAN §4, ADR-0005 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | P2-7 |
| D-29 | S-3: first MFA enrolment of an MFA-required user needs e-mail possession (invitation token, or a single-use 30 min enrolment link e-mailed to the account); first platform admin enrols in the CLI | PHASE_2_PLAN §4, ADR-0006 C-6.1 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | P2-1, P2-2 |
| D-30 | S-4: password, MFA and account resets are platform-admin CLI only in release 1; audited; revoke all sessions | PHASE_2_PLAN §4, ADR-0006 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | P2-11 |
| D-31 | S-5: sensitive self-service actions need re-authentication within 10 min (password, plus current TOTP when MFA is enabled) | PHASE_2_PLAN §4, ADR-0006 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | — |
| D-32 | S-6: dependencies `argon2-cffi`, `cryptography`, `segno` and a bundled common-password dataset | PHASE_2_PLAN §4–5, ENGINEERING_STANDARDS §7 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | pinned versions, verified licences, vulnerability audit (P2-12) |
| D-33 | A-1: invitation/enrolment e-mail sent synchronously to SMTP after commit (5 s timeout, delivery status, re-send issues a new token; link never shown to the inviter) until the Phase 4 outbox | PHASE_2_PLAN §4 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | P2-11 |
| D-34 | A-2: members of a suspended org get 403 `org_suspended` on that org's routes | PHASE_2_PLAN §4 | user | **Approved** 2026-12-31 (user, Phase 2 design review) | — |

| D-35 | Phase 2 (identity, tenancy, admin MFA) sign-off | [PHASE_2_REPORT.md](PHASE_2_REPORT.md) §6–§7 | user | **Approved** 2026-12-31 (user: "Sign off Phase 2") | Evidence: GitHub CI green on `8d969c4` (run 52928449720); PR #6 merged as `a2e8fcd`. Phase 3 needs the user's explicit authorisation |

### Phase 2 mandatory security conditions (user, 2026-12-31)
| Id | Condition |
|---|---|
| P2-1 | Admin accounts receive no application permissions before successful MFA enrolment |
| P2-2 | Enrolment tokens are single-use, short-lived and bound to the intended user |
| P2-3 | TOTP replay protection is mandatory |
| P2-4 | Database security functions have restricted execution privileges and a safe `search_path` |
| P2-5 | Tenant isolation is enforced through PostgreSQL RLS, including FORCE RLS |
| P2-6 | Platform database credentials are never available to ordinary application request handlers |
| P2-7 | Audit records stay append-only, with no application-level UPDATE or DELETE privileges |
| P2-8 | Passwords use Argon2id with documented parameters |
| P2-9 | AES-GCM keys are never committed to Git or written to application logs |
| P2-10 | Recovery codes are hashed, single-use and invalidated after consumption |
| P2-11 | Invitation and reset tokens never appear in logs or unintended API responses |
| P2-12 | All new dependencies and the password dataset have verified licences and vulnerability checks |

## User-added requirements (review round 1)
UR-1 … UR-6 are tracked as requirements in [TRACEABILITY.md](TRACEABILITY.md) § "User-added requirements":
- UR-1: tenant isolation is critical throughout;
- UR-2: negative tests for cross-tenant access, workers, WebSockets, exports and connection pooling;
- UR-3: Mosquitto verification before the ingestion architecture is final;
- UR-4: no Kafka/Redis/other infrastructure without a demonstrated requirement;
- UR-5: all architecture decisions in ADRs;
- UR-6: admin MFA before production.

## Review round 2 (2026-12-30)
- **Approved with conditions:** D-9 (C-9.x), D-10 (C-10.x), D-11 (C-11.x), D-14 (C-14.x), D-15 (C-15.x).
- **Approved provisionally:** D-12 (C-12.x).
- **Documentation updates (user instructions 1–3):**
  - SRS §3, §4.9 (new), §6, §9 amended;
  - PRP "Phase 0 decisions" added;
  - ARCHITECTURE_v1.0_SOURCE status banner added;
  - all 77 original requirements unchanged and traced.
- **Remaining open:** the routine items D-1, D-17, D-18, D-19, D-23, D-24 and D-22 (skills) are resolved by the user's Phase 0 sign-off. D-12 final acceptance follows MX-1.

## Phase 0 sign-off (2026-12-30): Phase 0 CLOSED
The user approved Phase 0 and authorised Phase 1, with these binding interpretations and conditions:

| Id | Interpretation / condition (user's wording, condensed) | Applies to |
|---|---|---|
| I-1 | Automated tests may create and destroy **isolated** test databases and synthetic test data; this never extends to real user data or production data | C-12.8, TEST_STRATEGY §1 |
| I-2 | Local storage measurement and scaled tests are allowed, **strict maximum 15 min and 5 GB**, enforced by the disk guard; the **40 GB free-space floor is mandatory** | C-12.7, ADR-0009 §3.5/§8, T-OPS-008 |
| I-3 | Webhook redirects are never followed; destinations and DNS resolution are validated; private, loopback, link-local and otherwise prohibited destinations are blocked | C-11.1–C-11.4, ADR-0013 |
| I-4 | Admin MFA applies to the entire authenticated admin session | C-6.1, ADR-0006, AUTHZ_MODEL §2.3 |
| SO-1 | D-12 stays provisionally approved; final retention acceptance depends on MX-1 results **and** a successful backup/restore validation | ADR-0009 |
| SO-2 | No full W2 workload locally | C-12.7 |
| SO-3 | No retention shortening or destructive data operation without explicit approval | C-12.8, CLAUDE.md |
| SO-4 | Preserve all tenant-isolation, authorisation, audit, webhook-security and fail-closed throttling requirements | UR-1, UR-2, C-11, C-15 |
| SO-5 | Keep the original 77 SRS requirement texts intact | SRS |

Routine decisions D-1, D-17, D-18, D-19, D-23, D-24 were accepted by this sign-off. D-22: no further skills installed.
