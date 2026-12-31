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

## Getting started (Phase 1 foundation)

What exists so far: a local stack (PostgreSQL 18 + TimescaleDB, Mosquitto, Mailpit) and backend `api`/`ingest`/`worker` processes that only report health and readiness, and a frontend shell with a System health page showing the live `/readyz` result. No product features yet. The engineering docs live in [docs/](docs/README.md).

**Requirements:** Docker Desktop (Compose v2), [uv](https://docs.astral.sh/uv/) 0.13+, git. Node.js 24 is required for the frontend.

From the repository root:

```sh
# 1. Create a local .env with random secrets (LOCAL ONLY; .env is git-ignored; values are never printed)
uv run --project backend iotnexus dev init-secrets
#    Already have a .env from an earlier version? Add the new keys without changing existing ones:
#    uv run --project backend iotnexus dev init-secrets --add-missing

# 2. Start the stack (all ports bind to 127.0.0.1)
docker compose -f infra/compose.yaml --env-file .env up -d --build --wait

# 3. Check readiness
curl http://127.0.0.1:18000/readyz

# 4. Run the backend checks and tests (integration tests use the isolated iotn_test_main database)
cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
uv run pytest
```

| Service | Host address |
|---|---|
| API | http://127.0.0.1:18000 (`/healthz`, `/readyz`, `/api/v1/docs`) |
| PostgreSQL | 127.0.0.1:15432 (database `iotnexus`; tests use `iotn_test_main`) |
| MQTT | 127.0.0.1:11883 (authentication required; no anonymous access) |
| Mailpit | http://127.0.0.1:18025 (SMTP on 11025) |

**Frontend** (needs Node.js 24; uses the running stack through Vite's proxy):

```sh
cd frontend
npm ci
npm run dev            # http://127.0.0.1:15173 (System health page shows live /readyz)
npm run lint && npm run format:check && npm run typecheck && npm test && npm run build
npx playwright install chromium   # once
npm run e2e            # end-to-end smoke test against the running stack
```

Backend host ports can be changed in `.env`. The frontend dev server reads `IOTN_HOST_FRONTEND_PORT` (default 15173) and `IOTN_API_ORIGIN` (default `http://127.0.0.1:18000`) from the environment. Stop the stack with `docker compose -f infra/compose.yaml --env-file .env down`. Do not add `--volumes` unless you intend to delete the local database permanently.

## First sign-in (Phase 2: identity, tenancy, admin MFA)

There is no default account. Create the first platform administrator on this machine. The command runs as the migration owner, asks for the password twice, and prints the TOTP secret and 10 recovery codes **once**:

```sh
# Run from the repository root while the stack is up; values come from your local .env (LOCAL ONLY)
IOTN_DB_HOST=127.0.0.1 IOTN_DB_PORT=15432 uv run --project backend --env-file .env \
  iotnexus admin create-platform-admin --email you@example.test --name "Your Name"
```

Then:
1. Open the web app (`npm run dev` in `frontend/`, http://127.0.0.1:15173).
2. Sign in, and enter the code from your authenticator app.
3. Under **Platform**, create an organisation and invite its administrator.

Invitation and MFA-setup e-mails go to the local Mailpit sink at http://127.0.0.1:18025. Nothing is really sent.

Account recovery is platform-CLI only (D-30). Each command is audited and signs the user out everywhere:
- `iotnexus admin reset-password --email …`
- `iotnexus admin reset-mfa --email …`
- `iotnexus admin deactivate-user --email …`
- `iotnexus admin reactivate-user --email …`

From the host, also set `IOTN_SMTP_HOST=127.0.0.1 IOTN_SMTP_PORT=11025` so the e-mailed links reach Mailpit.
