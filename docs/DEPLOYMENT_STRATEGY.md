# Deployment strategy — IoT Nexus 2.0

- **Status:** Proposed (Phase 0) · **Decision:** ADR-0010 · **Requirements:** NFR-PORT-001, NFR-SEC-002, FR-OPS-002/005/006

## 1. Environments
| Environment | Purpose | Status |
|---|---|---|
| `local` | development, demo, all automated tests | built in Phase 1 |
| `ci` | GitHub Actions, same Compose definitions | built in Phase 1 |
| `prod-like` (local) | built frontend behind a reverse proxy, TLS with a local dev CA, `IOTN_ENV=prod` checks on | Phase 8 |
| Hosted staging/production | real deployment | **not planned until a Phase 9 approval** (cost, exposure, data residency) |

### Mandatory gate before any non-local deployment: G-VULN (D-25, C-25.3)
No image may run anywhere except this development machine until `uv run python tools/vuln_gate.py --target nonlocal --deploy-images <images being deployed>` (run from `backend/`) passes on a **fresh** scan. Every critical/high finding must be **remediated**, or **explicitly re-accepted by the user for non-local use** per CVE, with a decision id and expiry, in `docs/security/vulnerability-exceptions.json`. The gate needs the exact list of images being deployed: it fails without one, and it fails if the list includes a dev-only image (Mailpit), so a deployment containing Mailpit can never pass. A scan error fails the gate. Status 2026-12-30: **FAIL, 79 blocking findings** (after the backend Perl removal). No non-local deployment is possible.

## 2. Local topology (Docker Compose)
| Service | Image | Host port (127.0.0.1) | Volume | Profile |
|---|---|---|---|---|
| postgres | `timescale/timescaledb:2.32.3-pg18@sha256:4deb…` (see `infra/versions.lock`) | 15432 | `pgdata` | default |
| mosquitto | `eclipse-mosquitto:2.1.4-alpine@sha256:fa12…` | 11883 (dev); 8883 TLS in prod-like (Phase 8) | `mosquitto-data` (dynsec JSON) | default |
| api | `iotnexus-backend:local` (built from `backend/Dockerfile`) | 18000 | — | default |
| ingest | same image, `iotnexus ingest` | — (metrics 9101 internal) | — | default |
| worker | same image, `iotnexus worker` | — (metrics 9102 internal) | — | default |
| frontend | Phase 1: Vite dev server on the **host** (`npm run dev`, Node 24), bound to 127.0.0.1, proxying `/readyz`, `/healthz` and `/api` to the API (same origin, ADR-0006). Nginx serving the built SPA as a Compose service arrives with prod-like mode (Phase 8) | 15173 (dev) / 8080 (prod-like, Phase 8) | — | host process (not in Compose yet) |
| mailpit | `axllent/mailpit:v1.35.1@sha256:1f1a…` | 18025 (UI), 11025 (SMTP) | — | default |
| simulator | backend image, `iotnexus simulate` | — | — | `sim` |
| webhook-sink | backend image, tiny receiver for tests and demos | 8099 | — | `test`, `sim` |
| prometheus, grafana | pinned official images | 9090, 3000 | provisioned config | `observability` |

Host ports avoid common local defaults (5432, 1883, 8000) and are configurable in `.env`. Phase 1 has no `sim`, `test` or `observability` profile yet: they are added with the phases that need them, rather than shipped as empty placeholders.

Rules:
- Image tags are pinned, and digests are recorded in Phase 1.
- Containers run as non-root where the image allows.
- Health checks gate `depends_on`.
- `migrate` runs as a one-shot service as `iotn_owner` before `api`, `ingest` and `worker` start.

## 3. Configuration and secrets
- Configuration comes from environment variables only, parsed by Pydantic Settings with validation at startup (fail fast with a clear message, without echoing values).
- `.env.example` is committed. It contains only obviously fake, local-only values, each line commented. `.env` is git-ignored.
- **The repository is public**: nothing secret is ever committed, demo credentials are created by the seed command, and `IOTN_ENV != local` makes the seed command refuse to run.
- Secrets in the local stack:
  - DB role passwords (`iotn_owner`, `iotn_app`, `iotn_platform`);
  - broker internal client passwords (`iotn-ingest`, `iotn-admin`);
  - `IOTN_DATA_KEY` (base64url 256-bit key: AES-256-GCM for TOTP seeds, HMAC key for recovery codes);
  - `IOTN_SESSION_KEY` (base64url 256-bit key binding CSRF tokens to sessions; must differ from the data key).

  A helper `iotnexus dev init-secrets` generates them into `.env` with random values. For an existing `.env`, `iotnexus dev init-secrets --add-missing` appends new keys without touching existing values. No secret is ever invented in chat or docs (CLAUDE.md).
- **Phase 2 confinement (P2-6, P2-9):** only the `api` service receives `IOTN_DATA_KEY`, `IOTN_SESSION_KEY` and `IOTN_DB_PLATFORM_PASSWORD`. In code, the platform password is read only by `iotnexus.ops.platform.db` (import-linter contract); the general `Settings` object never holds it. Keys are `SecretStr` and never logged.
- Other Phase 2 settings: `IOTN_REQUIRE_ADMIN_MFA` (default true), `IOTN_TRUSTED_PROXY_CIDRS` (forwarded-for headers are trusted only from these networks; empty by default), `IOTN_PUBLIC_ORIGIN` (Origin allowlist for unsafe methods), `IOTN_SMTP_HOST/PORT/TIMEOUT_S`, `IOTN_MAIL_FROM`.
- Startup checks (api role, implemented in Phase 2): missing, malformed, low-entropy or identical keys stop the process; in `IOTN_ENV=prod` it also refuses `IOTN_REQUIRE_ADMIN_MFA=false` and a non-https `IOTN_PUBLIC_ORIGIN`. Planned for later phases: refuse plain MQTT, non-TLS `IOTN_PUBLIC_URL`, wildcard origins, debug mode and default-looking keys.

## 4. Migrations
- Alembic, run by the `migrate` one-shot or `iotnexus db upgrade`. `/readyz` fails if the DB is not at head.
- **Phase 2 one-time step for an existing local volume:** migration 0003 needs the NOLOGIN role `iotn_definer`. Fresh volumes get it from `infra/postgres/init/02-definer-role.sh`. On an older volume, run that script once as the superuser: `docker compose -f infra/compose.yaml --env-file .env exec postgres sh /docker-entrypoint-initdb.d/02-definer-role.sh`. Migration 0003 stops with a clear message if the role is missing.
- TimescaleDB extension update (ADR-0004 C-4.5), for every TimescaleDB version bump:
  1. rehearse first with `infra/rehearsals/timescaledb-extension-update.sh <current image> <new image>` (synthetic data, isolated; it must PASS);
  2. re-scan the new image and review the D-25 exceptions;
  3. update `infra/versions.lock` and `infra/compose.yaml` together;
  4. restart Postgres on the new image, then run `ALTER EXTENSION timescaledb UPDATE;` as the first command of a fresh `psql -X` session;
  5. confirm with T-OPS-007.

  A PostgreSQL minor upgrade comes after any TimescaleDB update. Rehearsed 2026-12-31 for 2.32.2 → 2.32.3: [measurements/C-4.5-extension-update.md](measurements/C-4.5-extension-update.md).
- Expand/contract pattern for anything touching live tables. Destructive migrations (drops, rewrites) need explicit user approval (CLAUDE.md).

## 5. Backup and restore (FR-OPS-006)
1. `iotnexus ops backup`:
   - runs `pg_dump -Fc` (TimescaleDB-aware: `timescaledb_pre_restore()` / `post_restore()` on restore);
   - copies the Mosquitto dynsec JSON;
   - writes a manifest (versions, row counts per table, checksum).
2. `iotnexus ops restore <dir>` restores into an empty stack and verifies the manifest counts.
3. The drill is automated as T-OPS-006 in Phase 8. RPO/RTO targets are defined with the production target (Phase 9).

## 6. Production path (to be decided in Phase 9, requires approval)
| Option | Fit | Notes |
|---|---|---|
| Single VM + Compose + Caddy (auto TLS) | demo/staging, low cost | SPOFs remain; simplest ops |
| Kubernetes (managed) | HA, scaling | significant ops overhead for one team |
| Managed DB (Tiger Cloud) + containers | offloads DB ops | paid; TimescaleDB licence constraint means generic managed PG is unsuitable (ADR-0004) |

Phase 9 deliverables: cost estimate, exposure plan (TLS, firewall, ports), secret manager choice, data residency, and an RPO/RTO proposal. Each needs approval before any resource is created.
