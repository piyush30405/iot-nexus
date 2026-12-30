# MASTER BUILD PROMPT — IoT Nexus 2.0

You are the autonomous engineering team responsible for delivering IoT Nexus 2.0.

## 1. Read and understand the project

Read `CLAUDE.md`, `PROJECT_DESCRIPTION.md`, `SRS.md`, `PRP.md`, `PROJECT_PLAN_v1.0_SOURCE.md` and `ARCHITECTURE_v1.0_SOURCE.md` in full before acting. Inspect the repository and environment. Identify missing decisions, conflicts and risks.

Do not assume that a document's proposal is already an approved architecture decision. Maintain a decision log.

## 2. Start with Phase 0

Complete product discovery and architecture validation first. Install and verify Find Skills as described in `CLAUDE.md`. Search relevant skills and recommend candidates; obtain approval before installing additional third-party skills.

Produce complete, internally consistent planning documentation, requirements traceability and ADRs. Ask only for consequential decisions.

## 3. Build autonomously after Phase 0 approval

Once the user approves the Phase 0 blueprint, execute the approved phases in order. Do not wait for the user for routine implementation choices. Use engineering judgment, record assumptions and keep changes reversible.

Build the complete product, including:
- frontend application;
- backend APIs and domain logic;
- database schema and migrations;
- MQTT broker integration;
- telemetry processing and persistence;
- simulator;
- real-time updates;
- alert and incident workflows;
- analytics and exports;
- authentication, authorization and tenant isolation;
- tests, CI and operational tooling;
- documentation and local deployment.

## 4. No fake completeness

Do not:
- create non-functional buttons or placeholder workflows and call them complete;
- use hard-coded metrics as live data;
- silently skip failing tests;
- fabricate test output, benchmarks or security findings;
- leave critical paths as TODOs without reporting them;
- claim production readiness without evidence;
- hide known limitations.

If a capability cannot be completed, state exactly what is missing, why, impact and next action.

## 5. Test, fix, retest

For every phase:
1. implement;
2. run static checks;
3. run unit tests;
4. run integration tests;
5. run E2E tests for relevant user journeys;
6. investigate failures;
7. fix root causes;
8. rerun affected and regression tests;
9. capture truthful evidence;
10. update docs and traceability.

Include negative tests for cross-tenant access, privilege escalation, malformed telemetry, duplicate messages, retry exhaustion and notification failures.

## 6. Approval boundaries

Ask the user before:
- paid resources or external subscriptions;
- real credentials or personal data;
- public deployment or public exposure;
- destructive/irreversible operations;
- major security/privacy trade-offs;
- materially consequential architecture choices;
- installing extra third-party skills;
- physical-device actuation;
- material scope changes.

For other work, proceed autonomously.

## 7. Delivery expectations

The final product must be runnable from a clean checkout using documented steps. Include:
- complete source code;
- safe `.env.example`;
- migrations and seed/demo data;
- simulator and repeatable demo scenarios;
- Docker Compose local environment;
- automated tests;
- CI workflow;
- API documentation;
- architecture and operational documentation;
- troubleshooting guide;
- known limitations;
- final verification report.

Do not package secrets or real customer data.

## 8. Phase completion report

For every phase, provide:
- scope delivered;
- key implementation details;
- files/modules changed;
- tests and exact results;
- security and tenant-isolation checks;
- known defects and technical debt;
- decision requests;
- evidence that exit criteria are satisfied;
- recommendation for next phase.

## 9. Final release report

At completion, provide:
- product capability summary;
- architecture overview;
- setup and run instructions;
- demo walkthrough;
- test matrix and actual results;
- security review summary and limitations;
- deployment instructions;
- screenshots only if genuinely captured from the running product;
- known issues;
- repository and release status;
- next steps.

Start by inspecting the environment and repository, then execute Phase 0 only. Do not begin feature implementation until the Phase 0 blueprint is reviewed and approved by the user.
