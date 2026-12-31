# ADR-0011 — Languages, frameworks and toolchain

- **Status:** **Accepted** (Phase 0 sign-off, 2026-12-30, D-19). D-20 host Node 24: user action **done** (2026-12-31); D-21 repo settings: user action **done** (2026-12-31, `main-protection` ruleset active; see DECISION_LOG) · **Approval:** routine, except the host Node.js upgrade (environment change on the user's machine) · **Date:** 2026-12-30
- **Requirements:** NFR-MAINT-001, NFR-TEST-001, NFR-PORT-001, NFR-UX-001

## Context
The candidate stack was FastAPI and React + TypeScript. Host environment (observed 2026-12-30):
- Node v22.19.0, npm 11.21.3;
- Python 3.13.9 / 3.14.0, uv 0.13.9;
- Docker 29.10.2 / Compose v5.8.1;
- git 2.56, gh 2.108;
- no pnpm, poetry or psql.

## Decision (proposed)

### Backend
| Concern | Choice | Why |
|---|---|---|
| Language | **Python 3.13** (containers pinned; CI matrix adds 3.14 as non-blocking) | Mature wheel ecosystem; 3.14 promoted once CI is green |
| Package/env | **uv** (lockfile `uv.lock`) | Already installed; fast, reproducible |
| Web | **FastAPI** + Pydantic v2 + Uvicorn | Candidate stack; typed boundaries; OpenAPI generation |
| DB | **SQLAlchemy 2.x (async)** + **psycopg 3**; **Alembic** migrations | One driver for sync migrations and async app; LISTEN/NOTIFY support |
| MQTT | **paho-mqtt 2.x** (MQTT 5, `manual_ack`), wrapped in an asyncio adapter | Manual ack is required by ADR-0003. Whether `aiomqtt` exposes manual ack is verified in the Phase 4 spike; if it does, the thinner wrapper wins |
| Security libs | `argon2-cffi`, `cryptography` (AES-GCM), stdlib `secrets`/`hmac` | Established, minimal |
| Logging/metrics | `structlog`, `prometheus-client` | |
| Quality | **ruff** (lint + format, incl. `S` bandit rules), **mypy --strict**, `import-linter` (module contracts), `pip-audit` | |
| Tests | pytest, pytest-asyncio, hypothesis (payload/contract property tests), httpx AsyncClient, real Postgres + Mosquitto in Compose (no DB mocks in integration tests) | |

### Frontend
| Concern | Choice | Why |
|---|---|---|
| Runtime | **Node.js 24 LTS** (host currently 22.19.0; `skills` CLI already warns it requires ≥ 22.20.0) | Active LTS; 22.x is in maintenance |
| Package manager | **npm** with `package-lock.json` | Already installed; no extra tool |
| App | **React + TypeScript (strict) + Vite** | Candidate stack |
| Routing / data | React Router, **TanStack Query** (server state, retries, stale-time) | Server-state caching with explicit stale semantics fits FR-RT-004 |
| Forms / validation | React Hook Form + Zod; API types generated from OpenAPI (`openapi-typescript`) | Single source of truth for contracts |
| Charts | **Apache ECharts** (time axis, large series, accessible aria descriptions) | Handles 2,000-point series and zoom without custom code |
| UI | Own design tokens + accessible headless primitives (Radix UI) | Accessible keyboard and focus behaviour without building it |
| Quality | ESLint (typescript-eslint, jsx-a11y), Prettier, `tsc --noEmit`, `npm audit` | |
| Tests | Vitest + Testing Library + axe-core; **Playwright** E2E | |

### Repository and CI
- Monorepo: `backend/`, `frontend/`, `infra/`, `docs/`, `.github/workflows/`.
- The simulator lives in `backend/src/iotnexus/simulator`, so it shares the Pydantic MQTT contract models (no schema drift).
- CI: **GitHub Actions** (free for this public repository). Jobs: lint/type → unit → integration (Compose services) → E2E (Playwright) → `pip-audit`/`npm audit`.
- Secret scanning: GitHub's built-in secret scanning and push protection (free for public repos; enabling it is a repository setting the user must change). A third-party scanner action (e.g. gitleaks) needs separate approval (supply-chain).

## Implementation notes (Phase 1 WP5, 2026-12-31; no change to the decision)
- Versions resolved by npm: React 19.3, React Router 8.5, TanStack Query 5.109, Vite 8.4, TypeScript 6.0, Vitest 5.1, Playwright 1.66, typescript-eslint 8.79, Prettier 3.10.
- **ESLint is pinned to 9.x.** `eslint-plugin-jsx-a11y` 6.10.2 declares peer support only up to ESLint 9. The accessibility linting this ADR requires was kept, rather than forcing past the peer check (`--legacy-peer-deps`) or dropping the plugin. Revisit when jsx-a11y supports ESLint 10.
- OpenAPI-generated frontend types are deferred: the backend exposes no `/api/v1` routes yet (health endpoints are excluded from the schema). The `/readyz` response is validated at runtime in `features/health/api.ts`.

## Consequences
- Every dependency added later must state why an existing one does not suffice (`CLAUDE.md` supply-chain rule). Dependencies are pinned through lockfiles; Dependabot is proposed in Phase 1.
