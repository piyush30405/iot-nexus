# ADR-0005 — Tenant isolation: shared schema, composite FKs, RLS as defence in depth

- **Status:** **Accepted** (user, 2026-12-30, D-5) · **Approval: required** (security posture / tenant isolation) · **Date:** 2026-12-30
- **Acceptance notes (UR-1, UR-2):**
  - Tenant isolation is a **critical security requirement** for every phase. A cross-tenant defect is release-blocking at any severity.
  - Negative tests are mandatory for cross-tenant access at every boundary: REST and nested resources (T-IAM-005-*), background workers (T-IAM-014), WebSockets (T-RT-003, T-RT-007), exports and aggregates (T-AN-003), and **database connection pooling** (T-IAM-013).
- **Requirements:** FR-IAM-003/004/005/006, NFR-SEC-001/005, ARCH §4, SRS §9 open decision 4

## Context
Every tenant-owned record must be isolated across REST, nested resources, exports, WebSockets and background jobs. Isolation failures are the highest-impact defect class for this product. The design must also handle connection pooling, workers, platform admin, migrations and test isolation.

## Options
1. **Database per tenant.** Strongest isolation, but N migrations and N pools. Ingestion must route across DBs. Disproportionate for v1.
2. **Schema per tenant.** The same issues at a smaller scale. Poor fit with hypertables and continuous aggregates.
3. **Shared schema, `organization_id` column, application-layer scoping only.** Simple, but one missed `WHERE` clause leaks data.
4. **Shared schema + application scoping + composite foreign keys + PostgreSQL RLS** (defence in depth).

## Decision (proposed)
Option 4.

**Layer 1: trusted tenant context (application).**
- Tenant-scoped REST routes are `/api/v1/orgs/{org_id}/…`. A dependency resolves `TenantContext(org_id, user_id, role)` **only** from an active `memberships` row for the authenticated session's user. A client-supplied `org_id` alone grants nothing (FR-IAM-004).
- Services require a `TenantContext` argument. Repository methods take it and always filter on `organization_id`.
- A resource that is not found *or* belongs to another tenant returns **404 `resource_not_found`**, never 403 (FR-IAM-006). 403 is used only for "exists in your tenant but your role lacks permission".

**Layer 2: relational integrity (schema).**
- Every tenant table has `organization_id uuid NOT NULL`.
- Parents expose `UNIQUE (organization_id, id)`.
- Children reference `(organization_id, parent_id)` with a composite FK. A metric definition, rule, or incident therefore cannot point at another tenant's device, even through a bug.

**Layer 3: Row-Level Security (database).**
- Roles:
  - `iotn_owner` owns the tables and runs migrations only.
  - `iotn_app` is used by `api`/`ingest`/`worker`: `NOSUPERUSER NOBYPASSRLS`, not owner, DML grants only.
  - `iotn_platform` is `BYPASSRLS`, used only by the `ops/platform` module and the broker reconciler, through a separate connection pool. Its use is audited.
- Each tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY` with the policy `USING (organization_id = current_setting('app.org_id', true)::uuid) WITH CHECK (same)`. If the setting is missing it reads as NULL, so the policy matches **no rows** (deny by default).
- Context is set per transaction with `SELECT set_config('app.org_id', $1, true)` in a SQLAlchemy `after_begin` hook driven by the `TenantContext`. The setting is transaction-local: it is discarded at COMMIT/ROLLBACK, so it cannot persist on a pooled connection. Pool rules:
  - (a) no session-level `SET` anywhere (lint check for `SET app.` without `LOCAL`/`set_config(..., true)`);
  - (b) pool `reset_on_return='rollback'`;
  - (c) autocommit mode is forbidden for tenant pools, because each statement would run in its own transaction without the setting and would see zero rows, failing closed;
  - (d) PgBouncer, if introduced, must run in transaction mode, and the `LISTEN` connection bypasses it (ADR-0007).

  T-IAM-013 proves no leakage across checkouts and under concurrent interleaving.
- Ingestion must find a device before the tenant is known. It uses a narrow `SECURITY DEFINER` function `iotn_resolve_device(device_id) → (organization_id, state)` instead of a bypass role. It then sets `app.org_id` for the write transaction.
- Workers: each outbox row carries `organization_id`. The handler sets `app.org_id` from it and re-validates resource ownership before acting (ARCH §4).
- **Continuous aggregates cannot have RLS.** They are read only through `analytics` repository methods that apply `organization_id` filters, and they are covered by dedicated cross-tenant negative tests (T-AN-003).

**Platform administrator.** `users.is_platform_admin` grants platform operations (org lifecycle, health, org-admin assignment), **not** implicit read access to tenant telemetry, devices or incidents. Support access to tenant data, if ever needed, is a future audited "break-glass" feature (out of scope for v1).

**Test isolation.** Integration tests create two or more orgs per test through factories. Every resource endpoint has a generated cross-tenant negative test (T-IAM-005-*). A DB-level test asserts that `iotn_app` without `app.org_id` sees zero rows in every tenant table (catalogue-driven, so new tables are covered automatically).

## Rationale
Application scoping gives correct 404 semantics and good errors. Composite FKs make cross-tenant *relationships* impossible. RLS turns any missed filter into "no rows" instead of a leak. Each layer catches a different bug class.

## Consequences
- Small per-transaction overhead (`set_config`) and RLS predicate cost. `organization_id` leads tenant indexes so the predicate is index-friendly.
- Migrations must add RLS policies for every new tenant table → CI catalogue test fails if a table has `organization_id` without RLS enabled.
- Debugging as `iotn_app` requires setting `app.org_id`; this is documented.

## Risks
- Wrong use of the `iotn_platform` pool would bypass RLS → confined to one module, enforced by an import-linter contract, and every use is audited.
- A `SECURITY DEFINER` function could be misused → fixed `search_path`, returns only org id + state, `EXECUTE` granted only to `iotn_app`.
