# ADR-0010 — Deployment target and observability stack

- **Status:** **Accepted** (user, 2026-12-30). The production-target deferral (D-13) was approved in round 1; the local topology and observability stack were accepted at the Phase 0 sign-off. · **Date:** 2026-12-30
- **Portability obligations (from D-13):**
  - Configuration is environment-only.
  - There are no host-specific paths.
  - Images are OCI-standard.
  - The DB needs only PostgreSQL + TimescaleDB, with plain-PG fallback documented in ADR-0004.
  - Secrets come from env or files, so any secret manager can inject them.
  - The broker is behind the `BrokerAdmin` port.
  - No cloud-vendor SDKs appear in domain code.
- **Requirements:** FR-OPS-002/003/004/006, NFR-OBS-001, NFR-PORT-001, NFR-SEC-002

## Context
Workload, availability target, budget and data residency for production are unknown. `CLAUDE.md` forbids paid resources and public exposure without approval. The repository is public on GitHub.

## Decision (proposed)

### Now (Phases 1–8): local Docker Compose only
- Services:
  - `postgres` (timescaledb-pg18);
  - `mosquitto`;
  - `api`, `ingest`, `worker` (one image);
  - `frontend` (Vite dev server, or Nginx serving the build in `prod-like` mode);
  - `mailpit`.
- Profiles: `sim` (simulator), `observability` (Prometheus + Grafana with provisioned dashboards).
- All host ports bind to **127.0.0.1**.
- Secrets come from an untracked `.env`. `.env.example` holds only clearly fake, local-only values.
- Containers run as non-root.

### Production target: **deferred to Phase 9 with a separate approval**
Candidates to be costed then:
1. a single VM running Compose with Caddy TLS (cheapest);
2. Kubernetes;
3. managed services, with the TimescaleDB licence constraint (ADR-0004).

No cloud resources are created before approval.

### Observability
- **Logs:** structlog JSON to stdout. Fields: `ts`, `level`, `event`, `request_id`, `org_id` (when there is a tenant context), `process_role`. A redaction processor drops keys matching `password|secret|token|authorization|cookie`, and request bodies are never logged (FR-OPS-003). Correlation: `X-Request-ID` is accepted or generated, and propagated into outbox payloads.
- **Metrics:** `prometheus-client`. Each process exposes `/metrics` on an **internal** port that is not routed publicly. The named metric set is in `ARCHITECTURE.md` §9 (FR-OPS-004).
- **Health:** `/healthz` = process alive (no dependency checks). `/readyz` = DB reachable and Alembic at head; for `ingest`, also broker connected and subscribed (FR-OPS-002).
- **Tracing:** OpenTelemetry deferred to Phase 8. It will be added only if cross-process diagnosis needs it; until then, the request-id propagation above covers correlation.
- **Backups:**
  - `pg_dump` custom format with the TimescaleDB pre/post-restore procedure;
  - a copy of the Mosquitto dynsec state file;
  - a restore drill scripted and exercised in Phase 8 (FR-OPS-006, validated locally; target-environment validation in Phase 9).

## Consequences
FR-OPS-006 ("tested in the target deployment model") can only be fully closed after the Phase 9 target decision. It is tracked as a dependency in the traceability matrix.
