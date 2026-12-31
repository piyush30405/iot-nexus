# IoT Nexus 2.0 — Engineering documentation index

**Current phase:** none in progress. Phase 2 (identity, tenancy, admin MFA) is closed; Phase 3 is not started (needs authorisation) · **Status:** Phase 0 **closed** (signed off 2026-12-30; D-12 final after MX-1); Phase 1 **closed** (signed off 2026-12-31, D-26); Phase 2 **closed** (signed off 2026-12-31, D-35; CI green, merged into `main` as `a2e8fcd`); Phase 3 not started · **Last updated:** 2026-12-31

The root specs (`PROJECT_DESCRIPTION.md`, `SRS.md`, `PRP.md`, `PROJECT_PLAN_v1.0_SOURCE.md`, `ARCHITECTURE_v1.0_SOURCE.md`) are the **input baseline**. Their original text is preserved. After the Phase 0 reviews, `SRS.md` (§3, new §4.9, §6, §9), `PRP.md` (new "Phase 0 decisions" section, two annotations) and `ARCHITECTURE_v1.0_SOURCE.md` (status banner) were amended with dated notes, on the user's instruction, to remove conflicts with the approved decisions. The documents below are Phase 0 outputs. Each decision and deviation is recorded in [DECISION_LOG.md](DECISION_LOG.md).

| Document | Purpose |
|---|---|
| [PHASE_0_APPROVAL_SUMMARY.md](PHASE_0_APPROVAL_SUMMARY.md) | **Consolidated Phase 0 approval summary**: decision register, conditions, validation, exit criteria |
| [PHASE_0_REPORT.md](PHASE_0_REPORT.md) | Phase 0 completion report: environment, findings, consistency review, approvals needed |
| [DECISION_REVIEW_ROUND_2.md](DECISION_REVIEW_ROUND_2.md) | Outstanding decision review: D-9, D-10, D-11, D-14, D-15 and D-12 implications |
| [PRD.md](PRD.md) | Product requirements: scope cut, personas, journeys, workload assumptions, out-of-scope |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Architecture blueprint: C4 context/container/component, sequences, failure paths, SPOFs, metrics |
| [DATA_MODEL.md](DATA_MODEL.md) | Database design: tables, keys, constraints, indexes, RLS, retention |
| [API_SPEC.md](API_SPEC.md) | REST API conventions, error model, endpoint inventory |
| [MQTT_CONTRACT.md](MQTT_CONTRACT.md) | MQTT topics, payload schema v1, QoS, validation and quarantine rules |
| [WEBSOCKET_CONTRACT.md](WEBSOCKET_CONTRACT.md) | Real-time channel: handshake, subscription authorization, messages, reconnect |
| [AUTHZ_MODEL.md](AUTHZ_MODEL.md) | Roles and permission matrix, privilege-escalation rules |
| [THREAT_MODEL.md](THREAT_MODEL.md) | Trust boundaries, STRIDE threats, controls, residual risk |
| [TEST_STRATEGY.md](TEST_STRATEGY.md) | Test levels, tooling, environments, mandatory negative tests, evidence rules |
| [DEPLOYMENT_STRATEGY.md](DEPLOYMENT_STRATEGY.md) | Local environment, configuration, secrets, backup/restore, production path |
| [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md) | Repository layout, module rules, coding/commit conventions, Definition of Done |
| [ROADMAP.md](ROADMAP.md) | Phase gates, Phase 1 backlog, risk register |
| [TRACEABILITY.md](TRACEABILITY.md) | Requirement → design/ADR → module → test → status matrix |
| [DECISION_LOG.md](DECISION_LOG.md) | All decisions, approval status, deviations from the baseline |
| [adr/](adr/README.md) | Architecture Decision Records 0001–0011 |
| [PHASE_1_REPORT.md](PHASE_1_REPORT.md) | Phase 1 (foundation) completion report: what was built, tests run, findings |
| [PHASE_2_PLAN.md](PHASE_2_PLAN.md) | Phase 2 (identity, tenancy, admin MFA) architecture review and plan: **approved 2026-12-31** (D-27…D-34, conditions P2-1…P2-12) |
| [PHASE_2_REPORT.md](PHASE_2_REPORT.md) | Phase 2 (identity, tenancy, admin MFA) delivery report: work packages, security conditions, evidence, open items |
| [PHASE_3_PLAN.md](PHASE_3_PLAN.md) | Phase 3 (devices, credentials, broker gate G-BRK) architecture review and plan: **proposed, awaiting the user's security review** |
| [measurements/MX-1.md](measurements/MX-1.md) | MX-1 bounded storage measurement (D-12 evidence) |
| [security/VULNERABILITY_REVIEW_D25.md](security/VULNERABILITY_REVIEW_D25.md) | D-25 image vulnerability evidence: exact CVEs, exploitability, fixes, exposure, gate G-VULN |
| [LICENSES.md](LICENSES.md) | Third-party licence record (ADR-0004 C-4.3) |
| [engineering/SKILLS_REGISTRY.md](engineering/SKILLS_REGISTRY.md) | Find Skills workflow, evaluated and approved skills |
