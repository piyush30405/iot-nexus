# IoT Nexus 2.0 — Claude Code Project Pack

This folder contains the project handoff documents for building IoT Nexus 2.0 with Claude Code.

## Files

| File | What it contains |
|---|---|
| `PROJECT_DESCRIPTION.md` | Product vision, scope, users and capabilities |
| `SRS.md` | Functional/non-functional requirements and acceptance scenarios |
| `PRP.md` | Product behavior, user journeys, UX and release expectations |
| `CLAUDE.md` | Persistent engineering rules and approval boundaries |
| `MASTER_BUILD_PROMPT.md` | Main autonomous build instruction |
| `PROJECT_PLAN_v1.0_SOURCE.md` | Phases, deliverables and exit criteria |
| `ARCHITECTURE_v1.0_SOURCE.md` | Candidate architecture and technical decisions |

## Recommended use

1. Create or open a clean repository named `iot-nexus-2.0`.
2. Copy all eight Markdown files into the repository root.
3. Open the repository folder in Claude Code Desktop.
4. Start a fresh Claude Code conversation using Claude Opus for Phase 0.
5. Provide `MASTER_BUILD_PROMPT.md` and instruct Claude to read all project files.
6. Ask Claude to inspect the environment and install/verify Find Skills.
7. Let Claude complete Phase 0 planning only.
8. Review the Phase 0 report and approve consequential decisions.
9. Continue with Phase 1 after the blueprint is approved.

## Important

- This pack is a planning and handoff baseline, not proof that the architecture has been implemented or validated.
- The architecture document contains candidate decisions. Claude must evaluate them and record approved decisions as ADRs.
- Do not provide real credentials in chat or commit secrets.
- Do not approve paid infrastructure or public deployment without reviewing cost and security implications.
- Do not allow Claude to claim tests passed unless it actually ran them.
- Additional third-party skills require explicit approval.

## Phase 0 instruction

Use Claude Opus for product discovery and architecture evaluation. Do not begin application feature implementation until the user has reviewed and approved the Phase 0 blueprint.
