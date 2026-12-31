# Third-party licence record

Required by ADR-0004 C-4.3 and ENGINEERING_STANDARDS §7 (no AGPL/SSPL/BSL components without approval). Reviewed 2026-12-30 for the pinned versions in `infra/versions.lock` and `backend/uv.lock`. Re-check at every version bump and at the Phase 9 deployment-target decision.

## Infrastructure images
| Component | Version (pinned by digest) | Licence | Notes for SaaS use |
|---|---|---|---|
| PostgreSQL | 18.7 | PostgreSQL Licence (permissive) | — |
| TimescaleDB | 2.32.3 (image `timescale/timescaledb:2.32.3-pg18`) | Core: Apache-2.0. Compression, continuous aggregates, retention/job policies: **Timescale License (TSL)** | Verified that the image contains `timescaledb-tsl-2.32.3.so` (re-checked 2026-12-31 after the upgrade), so it is the full TSL build, not `-oss`. TSL allows using TimescaleDB as the database behind our SaaS. It forbids offering TimescaleDB itself as a hosted database service. Generic managed PostgreSQL does not ship TSL features (ADR-0004) |
| Eclipse Mosquitto | 2.1.4 (`eclipse-mosquitto:2.1.4-alpine`) | EPL-2.0 / EDL-1.0 (dual) | Chosen over EMQX ≥ 5.9 (BSL 1.1 restricts SaaS embedding; ADR-0002) |
| Mailpit | 1.35.1 | MIT | Local development only |
| Python base image | `python:3.13-slim` (Debian 13) | PSF licence + Debian package licences | — |

TimescaleDB usage telemetry is **disabled**: `TIMESCALEDB_TELEMETRY=off` plus `-c timescaledb.telemetry_level=off`, verified by test T-OPS-007.

## Backend Python dependencies (runtime)
FastAPI (MIT), Starlette (BSD-3), Uvicorn (BSD-3), Pydantic / pydantic-settings (MIT), SQLAlchemy (MIT), greenlet (MIT/PSF), psycopg 3 (LGPL-3.0, used unmodified as a library; obligations met by not modifying or statically embedding it), Alembic (MIT), structlog (MIT/Apache-2.0), prometheus-client (Apache-2.0).

**Phase 2 additions (D-32, verified 2026-12-31 from package metadata; `pip-audit` clean; exact versions pinned in `backend/uv.lock`):**

| Package | Version | Licence | Purpose |
|---|---|---|---|
| argon2-cffi | 25.1.0 | MIT | Argon2id password hashing (ADR-0006) |
| argon2-cffi-bindings | 26.2.0 | MIT | transitive (argon2-cffi) |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | AES-256-GCM for TOTP seeds (C-6.1) |
| cffi | 2.1.1 | MIT-0 | transitive (argon2-cffi-bindings, cryptography) |
| pycparser | 3.12 | BSD-3-Clause | transitive (cffi) |
| segno | 1.6.6 | BSD-3-Clause | TOTP enrolment QR code as SVG; no dependencies |

**Common-password list (D-32, download approved by the user 2026-12-31).** `backend/src/iotnexus/identity/data/common_passwords.txt` holds the 12+ character entries of SecLists `Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt`, plus a few project-authored entries.

| Item | Value |
|---|---|
| Source | https://github.com/danielmiessler/SecLists, commit `1a7bb9127eca9e6ff2fc0301c597fe6e16a0cb56` |
| Licence | MIT |
| Upstream file | 835,538 bytes, SHA-256 `c2e5696882c603b76bb67a47ee970897e5a76fc4c3f5547abe3d0ca340c576e0`; its git blob hash matches the repository listing |
| Bundled file | 1,205 entries, 18,619 bytes, SHA-256 `e6fdcc29e39eb1bee5cf485ee81dc5097a6eadc49800a72c75e397ba3e05ce19` |

The provenance is also recorded in the file's header. It is data only: never executed, and loaded at startup, failing closed if it is missing or empty.

## Frontend dependencies (Phase 1 WP5; resolved 2026-12-31)
- **Runtime (shipped in the built bundle):** React and React DOM (MIT), React Router (MIT), TanStack Query (MIT).
- **Development only:** Vite (MIT), @vitejs/plugin-react (MIT), TypeScript (Apache-2.0), ESLint (MIT), typescript-eslint (MIT), eslint-plugin-react-hooks (MIT), eslint-plugin-jsx-a11y (MIT), globals (MIT), Prettier (MIT), Vitest (MIT), jsdom (MIT), Testing Library (MIT), axe-core (MPL-2.0, used unmodified as a test tool, not shipped), Playwright (Apache-2.0).
- `npm audit`: 0 vulnerabilities (2026-12-31).

## Backend development tools (not shipped in the image)
ruff (MIT), mypy (MIT), pytest (MIT), httpx (BSD-3), import-linter (BSD-2), pip-audit (Apache-2.0), uv (MIT/Apache-2.0).

## Not used, by licence decision
EMQX ≥ 5.9 (BSL 1.1; ADR-0002). Redis is avoided for architectural reasons (ADR-0015), not licence reasons.
