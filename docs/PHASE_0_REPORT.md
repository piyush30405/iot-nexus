# Phase 0 completion report — Product discovery & engineering blueprint

- **Date:** 2026-12-30 · **Branch:** `main` (uncommitted working tree; nothing pushed) · **Executed by:** Claude Code (Opus 5.5)
- **Phase status:** Blueprint **complete and Proposed**. **Phase 0 is not closed** until the user approves the decisions in §7 (PROJECT_PLAN §2 exit criterion: "High-impact architecture decisions are approved").

## 0. Review round 1 outcome (2026-12-30)
The user reviewed this report. Statuses are maintained in [DECISION_LOG.md](DECISION_LOG.md); the §7 table below is the original proposal and is kept for history.

- **Approved:** D-2, D-5, D-8, D-13, D-16.
- **Approved with conditions:** D-3 (C-3.1–3.6), D-4 (C-4.1–4.6), D-6/D-7 (C-6.1: admin MFA before production).
- **Under review:** D-9, D-10, D-11, D-14, D-15 → analysis in [DECISION_REVIEW_ROUND_2.md](DECISION_REVIEW_ROUND_2.md).
- **Proposed, implications provided:** D-12 → [ADR-0009](adr/0009-retention-and-aggregation.md) rev. 2.
- **User actions:** D-20 (Node 24), D-21 (GitHub settings).
- **New requirements:** UR-1…UR-6 → TRACEABILITY; new tests T-IAM-013/014/015, T-RT-007, T-BRK-001…005, T-OUT-001…004, T-OPS-007, T-NFR-PERF-004/005; gate G-BRK added to ROADMAP.
- **Constraints kept:** nothing committed or pushed; Phase 1 not started.
- **Phase 0 remains open** until every decision is resolved. The Phase 0 approval summary will be prepared then.

## 0b. Review round 2 outcome (2026-12-30)
- **Approved with conditions:** D-9, D-10, D-11, D-14, D-15.
- **Approved provisionally:** D-12.
- The SRS, PRP and ARCHITECTURE_v1.0_SOURCE were amended to resolve conflicts.
- The consolidated state and the sign-off checklist are in **[PHASE_0_APPROVAL_SUMMARY.md](PHASE_0_APPROVAL_SUMMARY.md)**, which supersedes §7 of this report.

## 1. Objective
Validate scope and architecture, define contracts, the threat model, the test strategy and the deployment approach, set up the skills workflow, and produce traceable planning docs and ADRs. No application feature code was written (MASTER_BUILD_PROMPT §2, user instruction 10).

## 2. Environment inspection (observed, not assumed)
| Tool | Found | Assessment |
|---|---|---|
| OS | Windows 11 Home 10.0.26300, 22 logical CPUs | — |
| Docker | 29.10.2, Compose v5.8.1, Docker Desktop running, ~15.3 GiB RAM visible to Docker | sufficient for the W1 demo; W2 load tests may be tight (risk R-08) |
| Node / npm | **v22.19.0** / 11.21.3 | **below** the `skills` CLI engine requirement (`>=22.20.0`); recommend Node 24 LTS (D-20) |
| Python | 3.13.9 (`python`), 3.14.0 (`python3`, `py`) | 3.13 chosen for containers (ADR-0011) |
| uv | 0.13.9 | chosen package manager |
| git / gh | 2.56.1 / 2.108.0 | gh authenticated (repo metadata readable) |
| pnpm, yarn, poetry, psql | not installed | not needed (npm, uv; psql runs inside the container) |
| Repository | `origin = github.com/piyush30405/iot-nexus`, **PUBLIC**, default branch `main`, 1 commit, no `.gitignore` | public visibility drives secret posture (TH-28, R-09); `.gitignore` is the first Phase 1 task |

## 3. Find Skills
- **Verified state:**
  - `find-skills` (from `vercel-labs/skills`) was installed in `~/.agents/skills` for other agents, but **not for Claude Code**. `claude-code` was absent from its agent list and `~/.claude/skills/find-skills` did not exist.
- **Action (user-instructed):**
  - Ran `npx skills@latest add vercel-labs/skills --skill find-skills -g -a claude-code -y` with skills CLI 1.13.1.
  - It installed to `~/.claude/skills/find-skills`. Claude Code now lists the skill.
  - The CLI's risk panel showed Gen Safe, Socket 0 alerts, **Snyk Medium**. The cause is the skill's instruction to auto-install with `-y`. That step is overridden by project policy (SKILLS_REGISTRY §1).
- **Searches run:** 8 domain queries. Candidates were evaluated by publisher, stars, licence, activity, installs and overlap with skills already present.
- **Result:**
  - **No additional skills installed.**
  - Recommended for approval: `timescale/pg-aiguide` TimescaleDB skills (if ADR-0004 is approved) and, optionally, `fastapi/fastapi@fastapi`.

  See [engineering/SKILLS_REGISTRY.md](engineering/SKILLS_REGISTRY.md).

## 4. Critical evaluation of the candidate architecture: what changed and why
| Candidate (ARCHITECTURE_v1.0_SOURCE) | Phase 0 proposal | Evidence / reason |
|---|---|---|
| EMQX broker | **Mosquitto 2 + Dynamic Security** (ADR-0002) | EMQX ≥ 5.9 is BSL 1.1. The free grant excludes providing it "as a service or integrating it into a product … offered to third parties", which describes this SaaS. EMQX ≤ 5.8 (Apache-2.0) is frozen and unpatched |
| Redpanda/Kafka or simpler queue | **PostgreSQL transactional outbox** + broker persistent session with manual ack (ADR-0003) | Kafka would still need an outbox to avoid dual-write loss. The outbox gives atomic telemetry+job writes with zero new services. W2 (500 msg/s) is a small load; measured in Phase 8 |
| TimescaleDB "to evaluate" | **PG 18 + TimescaleDB 2.32** (ADR-0004) | Built-in retention, compression and rollups remove the largest custom-infra task. TimescaleDB 2.32 supports PG 18. **Constraint:** TSL features are absent from generic managed PG (affects the Phase 9 target) |
| RLS "consider" | **RLS adopted as defence in depth** + composite FKs + app scoping (ADR-0005) | The three layers catch different bug classes. Continuous aggregates cannot use RLS, so they get explicit repo scoping plus negative tests |
| "short-lived access credentials, refresh/revocation" | **Opaque server-side session cookie** (ADR-0006) | Instant revocation, no tokens in JS, the same mechanism authenticates the WebSocket. JWT would still need a denylist |
| Redis "if justified" | **Not used** (D-15) | Every candidate use (throttling, sessions, fan-out, queue) is met by Postgres at this scale |
| Org id in topic (implied by "identity mapping") | **Topic carries device id only** (D-18) | The tenant is derived from the registry; a topic cannot spoof another tenant |
| Phase 6 anomaly detection | **Deferred** (D-16) | FR-ALT-009 and PROJECT_DESCRIPTION §6 forbid ML claims without data or evaluation |

## 5. Deliverables (PROJECT_PLAN §2) — all created
| Deliverable | File |
|---|---|
| PRD | [PRD.md](PRD.md) |
| SRS / PRP | baseline files at the repo root (unchanged); refinements in PRD + DECISION_LOG |
| Architecture blueprint (C4 context/container/component, sequences, failure model, SPOFs, metric catalogue) | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Database design | [DATA_MODEL.md](DATA_MODEL.md) |
| API specification (REST, MQTT, WebSocket) | [API_SPEC.md](API_SPEC.md), [MQTT_CONTRACT.md](MQTT_CONTRACT.md), [WEBSOCKET_CONTRACT.md](WEBSOCKET_CONTRACT.md) |
| Permission matrix (SRS §3 "must be documented before implementation") | [AUTHZ_MODEL.md](AUTHZ_MODEL.md) |
| Threat model | [THREAT_MODEL.md](THREAT_MODEL.md) |
| Test strategy (with 76 planned test ids) | [TEST_STRATEGY.md](TEST_STRATEGY.md) |
| Deployment strategy | [DEPLOYMENT_STRATEGY.md](DEPLOYMENT_STRATEGY.md) |
| ADRs (the 10 required by ARCH §11 + toolchain) | [adr/](adr/README.md) 0001–0011 |
| Skills registry | [engineering/SKILLS_REGISTRY.md](engineering/SKILLS_REGISTRY.md) |
| Roadmap + risk register | [ROADMAP.md](ROADMAP.md) |
| Traceability matrix | [TRACEABILITY.md](TRACEABILITY.md) |
| Decision log | [DECISION_LOG.md](DECISION_LOG.md) |
| Engineering standards | [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md) |

## 6. Consistency validation

### 6.1 Automated checks (actually run)
Command: `python backend/tools/check_docs.py .` (from the repository root; the script was added to the repo in Phase 1 and runs in CI).

| Check | Final result |
|---|---|
| Every SRS FR/NFR id appears in TRACEABILITY | **77/77 traced** |
| Every test id referenced in any doc is defined in the TEST_STRATEGY catalogue | **pass** (first run flagged an off-catalogue suffix on the generated cross-tenant suite id in TRACEABILITY → normalised to the catalogue id) |
| All relative Markdown links resolve | **pass** (first run flagged this report as missing before it was written) |
| All `ADR-NNNN` references exist | **pass** (11 ADRs) |

The checker initially matched 0 SRS ids because of a regex bug: SRS writes `**FR-x:**` with the colon inside the bold. The bug was fixed and the check re-run. That is why the first result was not trusted.

### 6.2 Manual cross-document review: findings and resolutions
| # | Finding | Resolution |
|---|---|---|
| C-1 | ARCHITECTURE candidate (EMQX) conflicts with "no paid services without approval" once licensing is considered | ADR-0002 → Mosquitto; EMQX documented as a paid option |
| C-2 | SRS FR-IAM-007 says "refresh"; the chosen design has no refresh token | Sliding idle renewal is the refresh mechanism (ADR-0006); traced |
| C-3 | SRS §6 lists "Role / Permission" as entities | Fixed roles in code in v1 (D-14); the permission matrix replaces tables |
| C-4 | FR-OPS-006 requires backup testing "in the target deployment model", but the target is deferred | Local drill in Phase 8; target validation marked **Blocked** on the Phase 9 decision in TRACEABILITY |
| C-5 | PROJECT_DESCRIPTION success criterion 3 "create or access an isolated organization" vs invite-only onboarding | Met via CLI-bootstrapped platform admin + seeded local demo orgs (ADR-0006); depends on D-7 approval |
| C-6 | README says create a repo named `iot-nexus-2.0`; the actual repo is `iot-nexus` | Cosmetic; no action (repository naming is the user's call) |
| C-7 | CLAUDE.md "Read first" omits MASTER_BUILD_PROMPT.md, while MASTER_BUILD_PROMPT omits README.md | No conflict in substance; both were read |
| C-8 | Risk-id collision: ROADMAP `R-xx` vs THREAT_MODEL residual `R-xx` | Residual risks renamed `RR-xx` |
| C-9 | ADR-0003 claim query vs RLS on the outbox (DATA_MODEL) | ADR-0003 now specifies the `SECURITY DEFINER` claim function |
| C-10 | ARCH §2 lists "event transport if approved" in the Compose topology | None needed if D-3 is approved; Compose topology in DEPLOYMENT_STRATEGY §2 |
| C-11 | PROJECT_PLAN Phase 0 lists "SRS, PRP" as deliverables, which already exist as baseline | Baseline kept unchanged; deltas recorded in PRD/DECISION_LOG (no silent overwrite, per CLAUDE.md) |

## 7. Decisions requiring your approval
Each item has a recommendation; full alternatives and trade-offs are in the linked ADR.

| ID | Decision | Recommendation | Main alternative | Consequence of approving |
|---|---|---|---|---|
| D-2 | MQTT broker | **Mosquitto 2 + dynsec** | EMQX 5.9+ with commercial licence (paid) | DB↔broker reconciliation is required; no broker clustering in v1 |
| D-3 | Event transport | **Postgres outbox, no Kafka** | Redpanda (+1 stateful service) | DB is the single throughput bottleneck, measured in Phase 8 |
| D-4 | Telemetry store | **PG 18 + TimescaleDB** | Plain PG partitioning (more custom code, any managed PG) | Production must be self-hosted PG or Tiger Cloud |
| D-5 | Tenant isolation | **Shared schema + composite FKs + FORCE RLS** | App-layer scoping only | Small per-tx overhead; stricter migrations |
| D-6 / D-7 | Auth & onboarding | **Server-side sessions; invite-only; CLI platform admin; no MFA in v1** | Keycloak OIDC (MFA/SSO, heavy) | RR-01 (no MFA) accepted for release 1 |
| D-8 | Platform admin data access | **No implicit tenant access** | Platform admin can read all tenants | Support debugging requires membership |
| D-12 | Retention defaults & workloads W1/W2/W3 | **Approve as proposed** (raw 30 d / 1 m 180 d / 1 h 2 y; W2 = 500 msg/s) | Your numbers | Sets the Phase 8 load-test targets |
| D-13 | Deployment | **Local only now; production target decided in Phase 9** | Pick a target now | FR-OPS-006 target validation waits |
| D-16 | Anomaly detection | **Defer out of release 1** | Build it in Phase 6 | Smaller, verifiable Phase 6 |
| D-20 | Host Node.js | **You install Node 24 LTS** (I should not change system software) | Stay on 22.19 (unsupported by some tooling) | Needed before Phase 1 frontend work |
| D-21 | Repo settings | **You enable GitHub secret scanning + push protection and protect `main`** | Rely on `.gitignore` only | Public-repo leak protection |
| D-22 | Extra skills | **Install none now**; optionally `timescale/pg-aiguide` TimescaleDB skills after D-4 | Install now | No change to current tooling |

Also accepted as part of D-5/D-6 unless you object: residual risks RR-01…RR-07 ([THREAT_MODEL.md](THREAT_MODEL.md) §4).

## 8. Unresolved issues and risks
- **Not verified yet (spikes SP-1..3, ROADMAP §3):**
  - Mosquitto shared-subscription persistence while all consumers are offline;
  - manual-ack support in the chosen asyncio MQTT client;
  - NOTIFY throughput.

  The design states these assumptions explicitly and has fallbacks.
- **Estimates only:** resource figures (ARCHITECTURE §8) and latency targets (PRD §5) are targets/estimates, **not measurements**.
- Node 22.19 is below some tooling's engine requirements.
- The working tree contains these docs **uncommitted**. Nothing was pushed to the public remote.

## 9. Commands actually run (summary)
- `git ls-files`, `git remote -v`, `gh repo view --json visibility,defaultBranchRef`
- tool version checks (`node`, `npm`, `python`, `uv`, `docker`, `docker compose`, `docker info`, `git`, `gh`)
- `npx skills@latest --version`, `npx skills@latest add vercel-labs/skills --skill find-skills -g -a claude-code -y`, `npx skills@latest find <8 queries>`, `npm view skills@latest engines`
- `gh api repos/<owner>/<repo>` for 5 candidate skill repos; `gh api search/code` for skill paths
- web research: EMQX licence FAQ and LICENSE; TimescaleDB release notes and support matrix
- the doc consistency script (§6.1), re-run after each fix until it passed (5 runs)

No application builds or tests exist yet, so **no tests were run**, and none are claimed.

## 10. Next recommended task
After approval:
1. Mark the approved ADRs **Accepted** and update DECISION_LOG.
2. Commit the Phase 0 docs on a `phase-0/blueprint` branch and open a PR.
3. Start **Phase 1 (Foundation)** using the ROADMAP §2 backlog.

**Suitable model:** Claude Sonnet for the Phase 1 scaffolding (well-specified, mechanical). Claude Opus for Phases 2 and 4 (tenant isolation and ingestion semantics), and for the spikes.
