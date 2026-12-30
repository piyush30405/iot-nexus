# ADR-0004 — Telemetry storage: PostgreSQL 18 + TimescaleDB

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-4). Engine choice accepted; chunk, compression and retention *numbers* stay under ADR-0009 (Proposed). · **Approval: required** (licence + long-term data platform) · **Date:** 2026-12-30

## Conditions of acceptance (user, 2026-12-30): validation checklist
Each item is done in Phase 1 (or the phase named) and its evidence is recorded in the phase report.

| # | Condition | Concrete action | Evidence / test |
|---|---|---|---|
| C-4.1 | Pin compatible versions | Pin `timescale/timescaledb:<2.32.x>-pg18` by **tag and digest**; record PG minor + TimescaleDB version from `SELECT version(), extversion FROM pg_extension`; CI fails if runtime versions differ from `infra/versions.lock` | T-OPS-007 |
| C-4.2 | Validate extensions | Allow-list `timescaledb`, `citext` (and `pgcrypto` only if needed); migration asserts exact extension versions; no other extensions without an ADR | T-OPS-007 |
| C-4.3 | Validate licensing | Confirm image variant ships TSL features (not `-oss`); record TSL terms reviewed (date, URL) in `docs/LICENSES.md`; re-check at Phase 9 deployment-target decision | review record |
| C-4.4 | Validate Docker images | Official publisher only; digest pinned; image vulnerability scan (`docker scout cves` or equivalent free tool) result recorded; non-root runtime verified | Phase 1 report |
| C-4.5 | Validate migration procedures | Alembic upgrade-from-empty and downgrade in CI (T-OPS-005); TimescaleDB extension update procedure (`ALTER EXTENSION timescaledb UPDATE`) rehearsed on a copy with data before any version bump; PG minor upgrade order (TimescaleDB first) in runbook | T-OPS-005, T-OPS-007 |
| C-4.6 | Backup/restore of hypertables and caggs | `timescaledb_pre_restore()`/`post_restore()` path exercised | T-OPS-006 (Phase 8) |
- **Requirements:** FR-TEL-008/009/012, FR-AN-002/003, NFR-PERF-002, SRS §9 open decision 3

## Context
Telemetry is append-mostly, time-ordered, and queried by device × metric × time range with aggregation. We must provide retention and downsampling (FR-TEL-012) and bounded queries (FR-AN-003). The rest of the data (identity, devices, rules, incidents, audit) is relational. Evidence (2026-12-30): TimescaleDB 2.32.x supports PostgreSQL 16–18. The 2.32 binary packages require the latest PG minor (timescale/timescaledb#11231), so we pin image tags, not distro packages.

## Options
| Option | Retention / downsampling | Ops | Licence / portability |
|---|---|---|---|
| A. **Plain PostgreSQL 18**, native declarative partitioning by time | Hand-written: partition create/drop jobs, rollup tables + refresh jobs | 1 service; all managed PG offerings work | PostgreSQL licence |
| B. **PostgreSQL 18 + TimescaleDB 2.32 (Community)** | Built in: hypertables, `add_retention_policy`, columnstore compression, continuous aggregates with refresh policies | 1 service (official `timescale/timescaledb` image) | Compression, continuous aggregates and policies are under the **Timescale License (TSL)**: free to use, including as the backend of our SaaS; forbids offering TimescaleDB itself as a DBaaS. **Most cloud managed PG (RDS, Cloud SQL, Azure) ship only the Apache-2 subset** → deployed target must be self-hosted PG or Tiger Cloud |
| C. Separate TSDB (InfluxDB, ClickHouse) + PostgreSQL | Built in | +1 stateful service; no transactional joins with tenancy/RLS; two backup regimes | Mixed |

## Decision (proposed)
Option B. One PostgreSQL 18 instance with the TimescaleDB extension. Telemetry tables are hypertables; everything else is ordinary tables in the same database.

- `telemetry_points` hypertable, narrow layout (one row per metric value), partitioned on `event_time`. The chunk interval is set per workload (ADR-0009).
- Columnstore compression of older chunks, `segmentby = organization_id, device_id, metric_id`, `orderby = event_time DESC`. The compression age is set in ADR-0009.
- Continuous aggregates `telemetry_1m` and `telemetry_1h` (min/max/avg/count/sum), real-time aggregation on.
- Retention policies per ADR-0009.
- Image pinned by full tag (e.g. `timescale/timescaledb:2.32.x-pg18`); exact tag fixed and verified in Phase 1.

Portability guard: domain queries go through a `TelemetryStore` repository. Plain-PG equivalents (partitioning + rollups) are documented, so the deployment target could move to option A without touching domain code.

## Rationale
Option B removes the largest piece of custom infrastructure code (partition/rollup/retention jobs) that option A would need. It keeps a single transactional store, which ADR-0003 (outbox atomicity) and ADR-0005 (RLS) depend on. Option C contradicts both.

## Consequences
- **Deployment constraint:** a managed cloud PG without TSL features is ruled out unless we fall back to option A. This is part of the deployment-target decision (ADR-0010).
- Continuous aggregates do **not** support RLS → tenant scoping for aggregate reads is enforced in the service/repository layer and covered by explicit negative tests (ADR-0005).
- Upgrades: TimescaleDB must be upgraded before PostgreSQL minor/major upgrades. This goes in the runbook.

## Risks
- TSL licence terms could change → TSL code is isolated behind `TelemetryStore`; option A remains a documented fallback.
- Packaging/version coupling (issue #11231) → pinned container tags; the upgrade procedure is tested in Phase 8.

## Revisit when
The deployment target requires a managed PG without TimescaleDB, or measured analytics queries need columnar scale beyond TimescaleDB.
