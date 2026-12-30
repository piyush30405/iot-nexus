# Engineering standards — IoT Nexus 2.0

- **Status:** Proposed (Phase 0); applies from Phase 1. Complements `CLAUDE.md` (policy) with concrete conventions.

## 1. Repository layout (target, created in Phase 1)
```
backend/
  pyproject.toml, uv.lock
  src/iotnexus/{api,ingest,worker,identity,orgs,devices,telemetry,alerts,notifications,analytics,audit,ops,simulator,db}/
  src/iotnexus/db/migrations/   # Alembic; inside the package so it ships in the image (Phase 1)
  tests/{unit,integration}/
  tools/                 # standalone measurement/ops scripts (e.g. MX-1), not shipped in the image
frontend/
  package.json, package-lock.json, vite.config.ts
  src/{app,components,features/<area>,api (generated types),lib,styles/tokens}/
  tests/ (Vitest) · e2e/ (Playwright)
infra/
  compose.yaml, mosquitto/, postgres/init/, prometheus/, grafana/
contracts/
  openapi/v1.json, mqtt/telemetry.v1.schema.json   # generated, committed, diffed in CI
docs/ (this tree)
.github/workflows/ci.yml
.env.example, .gitignore, README.md (setup)
```

## 2. Backend module rules
- Each domain module has `models.py` (SQLAlchemy), `schemas.py` (Pydantic I/O), `repository.py` (tenant-scoped queries), `service.py` (the module's public API; business rules) and `policy.py` where authorisation logic lives.
- Routers: parse and validate input, resolve `TenantContext`, call **one** service method, map domain errors to the error envelope. No SQL and no business rules in routers or MQTT handlers.
- Domain errors are typed exceptions (`NotFound`, `PermissionDenied`, `InvalidTransition`, `Conflict`) mapped centrally to HTTP codes.
- Time comes from an injected `Clock`. Randomness for security uses `secrets`; for the simulator, a seeded `random.Random`.
- Every external call (DB, broker, SMTP, HTTP) has a timeout. Retries are bounded and live only in the outbox runner or the documented client adapters.

## 3. Frontend rules
- Feature folders by product area. Shared UI primitives in `components/`; design tokens in `styles/tokens`.
- All server state through TanStack Query hooks generated around typed API clients. Never hard-code dashboard numbers (CLAUDE.md).
- Every data view implements five states: `loading`, `empty`, `error` (with retry), `stale` (with last-updated time), `success`. A shared `<DataState>` component enforces this, tested by T-NFR-UX-003.
- Accessibility:
  - semantic elements first;
  - every control labelled;
  - a visible focus ring;
  - status never conveyed by colour alone (icon + text);
  - charts have a text summary and a table alternative.
- Simulated/demo data is visibly labelled "Simulated device" in the UI.

## 4. Coding conventions
- Python:
  - ruff format + lint (rule sets `E,F,I,B,UP,S,ASYNC,SIM,RUF`);
  - mypy `--strict` on `src/`;
  - type hints required;
  - no `# type: ignore` without an inline reason.
- TypeScript:
  - `strict: true`;
  - `noUncheckedIndexedAccess`;
  - no `any` without an eslint-disable comment with a reason.
- Comments explain *why*, not *what*. Known shortcuts are tagged `shortcut: <limit>, <when to upgrade>`.

## 5. Git workflow
- `main` is protected (needs the user to change the repository setting). Work happens on short-lived branches `phase-N/<topic>`, merged by PR with green CI.
- Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`), focused commits, no secrets, no generated caches or build output, no local DBs.
- No force-push and no branch deletion without approval (CLAUDE.md).

## 6. Definition of Done (per requirement / task)
1. Behaviour implemented per its spec and ADRs.
2. Unit and integration tests, including the negative cases, added and passing locally and in CI.
3. Authorisation and tenant-isolation tests for any new resource, route, job or subscription.
4. Logs and metrics added for new failure modes; no secrets logged.
5. Contracts regenerated (OpenAPI, MQTT schema) and docs/ADRs updated.
6. Traceability row updated with test ids and evidence.
7. Works in the documented local environment from a clean checkout.

## 7. Dependency policy
New dependencies need: a purpose, the reason the standard library or an existing dependency is insufficient, maintenance status, licence, and transitive weight. They are pinned via lockfiles. Licences must be compatible with SaaS use (no AGPL/SSPL/BSL components without approval).
