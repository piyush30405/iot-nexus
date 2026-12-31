# Database design — IoT Nexus 2.0

- **Status:** Proposed (Phase 0) · **Engine:** PostgreSQL 18 + TimescaleDB 2.32 (ADR-0004) · **Isolation:** ADR-0005 · **Retention:** ADR-0009
- The physical schema is created only through Alembic migrations (FR-OPS-005). This document is the design target. Column lists show the important columns, not every audit timestamp.

## 1. Conventions
- **Primary keys:** `uuid DEFAULT uuidv7()`, native in PG 18. IDs are time-ordered, which keeps index locality, and are non-enumerable.
- **Timestamps:** `timestamptz`, always UTC on the wire. `created_at` / `updated_at` on mutable tables.
- **Tenant tables:** `organization_id uuid NOT NULL REFERENCES organizations(id)`, `UNIQUE (organization_id, id)`, children use composite FKs, and RLS is `ENABLE` + `FORCE` with policy `org_isolation` (ADR-0005).
- **Enumerations:** `text` + `CHECK` constraints, not PG enums. They are easier to migrate.
- **Optimistic locking:** `version int NOT NULL DEFAULT 1` on user-editable aggregates (devices, rules, incidents).
- **Soft lifecycle over deletes:** users, devices and memberships are deactivated, not deleted. Hard deletes happen only for expired ephemeral data.

## 2. Entity overview
```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : holds
  users ||--o{ user_sessions : has
  organizations ||--o{ invitations : issues
  organizations ||--o{ devices : owns
  devices ||--o{ metric_definitions : defines
  devices ||--o{ device_credentials : has
  devices ||--o{ device_status_events : logs
  devices ||--|| device_latest_values : "latest per metric"
  devices ||--o{ telemetry_points : emits
  organizations ||--o{ alert_rules : configures
  alert_rules ||--o{ rule_device_state : tracks
  alert_rules ||--o{ incidents : raises
  incidents ||--o{ incident_events : history
  incidents ||--o{ notification_attempts : notifies
  organizations ||--o{ notification_channels : configures
  organizations ||--o{ audit_events : records
```

## 3. Tables

### 3.1 Identity and tenancy
| Table | Key columns | Constraints / indexes | RLS |
|---|---|---|---|
| `organizations` | id, name, slug, status (`active|suspended`), settings jsonb | `UNIQUE(slug)` | policy `id = app.org_id` (read own org); platform pool for listing |
| `users` | id, email (citext), display_name, password_hash, is_platform_admin, status (`active|deactivated`), password_changed_at | `UNIQUE(email)` | none: global table. Accessed only by the `identity` module; never returned cross-org except the member's own fields |
| `memberships` | id, organization_id, user_id, role (`org_admin|engineer|operator|analyst`), status (`active|deactivated`) | `UNIQUE(organization_id, user_id)`; index `(user_id) WHERE status='active'` | org_isolation |
| `invitations` | id, organization_id, email, role, token_hash, invited_by, expires_at, accepted_at, revoked_at | `UNIQUE(token_hash)`; partial unique `(organization_id, email) WHERE accepted_at IS NULL AND revoked_at IS NULL` | org_isolation; accept-by-token goes through a narrow `SECURITY DEFINER` lookup |
| `user_sessions` | id, user_id, token_hash, created_at, last_seen_at, idle_expires_at, absolute_expires_at, ip, user_agent | `UNIQUE(token_hash)`; index `(user_id)` | none (global; identity module only) |
| `auth_throttle` | key (`email:…` / `ip:…`), window_start, failures, locked_until | PK `(key)` | none |

The `ip` and `user_agent` columns hold personal data. They are kept only for the session's lifetime + 7 days (PRD §6.6).

### 3.2 Devices
| Table | Key columns | Constraints / indexes |
|---|---|---|
| `devices` | id (also the MQTT client id), organization_id, external_id (user-facing, e.g. `boiler-01`), name, state (`provisioning|active|suspended|decommissioned`), tags text[], location jsonb (optional, free-form site metadata, not GPS tracking), expected_interval_s (default 20), connectivity (`online|stale|offline|never_seen`), last_seen_at, version | `UNIQUE(organization_id, external_id)`; `CHECK external_id ~ '^[a-z0-9][a-z0-9._-]{1,62}$'`; GIN `(tags)`; `(organization_id, state)`; `(organization_id, connectivity)` |
| `metric_definitions` | id, organization_id, device_id, key, display_name, value_type (`float|bool`), unit (UCUM code, e.g. `Cel`, `kPa`, `%`), min_valid, max_valid (optional physical-plausibility bounds), enabled | `UNIQUE(organization_id, device_id, key)`; FK `(organization_id, device_id) → devices`; `CHECK key ~ '^[a-z][a-z0-9_]{0,63}$'` |
| `device_credentials` | id, organization_id, device_id, kind (`mqtt_password`), fingerprint (first 4 chars of SHA-256 of the secret, for UI confirmation), created_at, created_by, revoked_at | partial unique `(device_id) WHERE revoked_at IS NULL` (one active credential); **no secret or hash stored** (ADR-0002) |
| `device_status_events` | id, organization_id, device_id, kind (`state_changed|connectivity_changed`), from_value, to_value, reason, actor, occurred_at | `(organization_id, device_id, occurred_at DESC)`; `(organization_id, occurred_at, id)` for the `since` change feed (ADR-0007 C-9.4); retention 400 d |

Device lifecycle FSM (FR-DEV-007), validated in `devices.service` and audited:
`provisioning → active`, `active ⇄ suspended`, `active|suspended → decommissioned` (terminal: the broker client is deleted and the credential revoked; history is kept).

### 3.3 Telemetry
| Table | Type | Key columns | Constraints / indexes |
|---|---|---|---|
| `telemetry_points` | **hypertable** on `event_time`; chunk interval per workload (ADR-0009 V-4) | organization_id, device_id, metric_id, event_time, value double precision, ingested_at, schema_version smallint (no per-point `message_id`, ADR-0009 V-3) | `UNIQUE (device_id, metric_id, event_time)`: the idempotency key (it includes the partition column, as hypertables require) and also the series-query index, since `device_id` is globally unique; no second index. Compression segmentby `organization_id, device_id, metric_id` |
| `telemetry_1m`, `telemetry_1h` | continuous aggregates, compressed (ADR-0009 V-2) | organization_id, device_id, metric_id, bucket, min, max, sum, count, sum_sq (avg/stddev derived) | **no RLS possible**: accessed only via `analytics` repository with an explicit org filter (ADR-0005) |
| `device_latest_values` | table | organization_id, device_id, metric_id, event_time, value, ingested_at | PK `(device_id, metric_id)`; upsert `WHERE excluded.event_time > device_latest_values.event_time` (late events never regress "latest") |
| `quarantined_messages` | hypertable on `received_at`, 1-day chunks | id, organization_id (nullable if device unresolved), device_id (nullable), topic, reason (code), detail (short, sanitized), payload bytea (≤ 16 KiB), received_at | `(organization_id, received_at DESC)`; RLS: rows with NULL org are visible only via the platform pool |

Idempotency strategy (FR-TEL-005):
- The **logical identity** of a reading is `(device_id, metric_id, event_time)`.
- `msg_id` is **not** the dedup key, so devices that reuse IDs cannot create duplicates. It is not stored per point (ADR-0009 V-3); it is kept in logs and in `quarantined_messages`. The message itself is identified by `(device_id, event_time)` (ADR-0012).
- A conflicting *different* value at the same key keeps the first value and increments `iotn_ingest_conflicts_total`; the conflict is not silently overwritten.

### 3.4 Alerts and notifications
| Table | Key columns | Constraints / indexes |
|---|---|---|
| `alert_rules` | id, organization_id, name, scope_kind (`device|tag`), scope_device_id, scope_tag, metric_key, operator, threshold, clear_threshold, duration_s, severity, cooldown_s, auto_resolve, enabled, version | FK `(organization_id, scope_device_id) → devices`; `CHECK` that exactly one scope is set; `(organization_id, enabled, metric_key)` |
| `rule_device_state` | organization_id, rule_id, device_id, state (`ok|pending|firing`), pending_since, last_event_time, last_value, version | PK `(rule_id, device_id)`; composite FKs to the rule and device |
| `incidents` | id, organization_id, rule_id, rule_version, device_id, severity, state (`open|acknowledged|resolved`), breach_started_at (event time), breach_ended_at, detected_late bool, opened_at (detection time), acknowledged_at/by, resolved_at/by, condition_cleared_at, occurrence_count, last_triggered_at, trigger_value, version | **partial unique `(rule_id, device_id) WHERE state <> 'resolved'`** (dedup, FR-ALT-004); `UNIQUE (rule_id, device_id, breach_started_at)` (late-path idempotency, ADR-0008 §3.3); `(organization_id, state, severity, opened_at DESC)` |
| `incident_events` | id, organization_id, incident_id, kind (`opened|occurred|acknowledged|resolved|condition_cleared|notification_dead|late_breach_detected|late_breach_confirmed|suppressed|rule_edited`), actor, note, details jsonb, occurred_at | `(incident_id, occurred_at)`; `(organization_id, occurred_at, id)` for the `since` change feed (ADR-0007 C-9.4) |
| `notification_channels` | id, organization_id, kind (`email|webhook`), name, config jsonb (recipients / url), secret_ciphertext bytea (AES-GCM, webhook only), previous_secret_ciphertext + previous_secret_expires_at (rotation overlap, ADR-0013 C-11.6), enabled, min_severity | `(organization_id, enabled)` |
| `notification_attempts` | id, organization_id, incident_id, channel_id, attempt_no, status (`pending|succeeded|failed|dead`), next_attempt_at, response_code, error_class, latency_ms, created_at | `UNIQUE(incident_id, channel_id, attempt_no)`; `(organization_id, incident_id)` |

### 3.5 Platform
| Table | Key columns | Notes |
|---|---|---|
| `outbox` | id, organization_id, kind, dedupe_key (nullable; partial unique `(kind, dedupe_key) WHERE status='pending'` for coalescing `rule_backfill`, ADR-0008 §3.4), payload jsonb, status (`pending|running|succeeded|dead`), attempts, max_attempts, next_attempt_at, locked_until, last_error_code, request_id, created_at | partial index `(next_attempt_at) WHERE status='pending'`; RLS **not** applied to the claim query: workers claim via a `SECURITY DEFINER` `iotn_claim_jobs(kind, n)` function, then run each job with `app.org_id = job.organization_id` |
| `audit_events` | id, organization_id (nullable for platform), actor_type, actor_id, action, target_type, target_id, request_id, ip, details jsonb, occurred_at | append-only: `iotn_app` has `INSERT, SELECT` only (no UPDATE/DELETE); `(organization_id, occurred_at DESC)`, `(organization_id, action, occurred_at DESC)` |

## 4. Access patterns → indexes
| Query | Index |
|---|---|
| Fleet list by status/tag, paginated | `devices(organization_id, connectivity)`, GIN `tags`, keyset on `(organization_id, id)` |
| Device latest values | PK `device_latest_values(device_id, metric_id)` |
| Series for one device metric over a range | unique `telemetry_points(device_id, metric_id, event_time)` (backward scan for DESC) / cagg bucket index |
| Open incidents dashboard | `incidents(organization_id, state, severity, opened_at DESC)` |
| Rules for an incoming metric | `alert_rules(organization_id, enabled, metric_key)` |
| Session lookup per request | `user_sessions(token_hash)` unique |
| Outbox claim | partial `outbox(next_attempt_at) WHERE status='pending'` |
| Audit search | `audit_events(organization_id, occurred_at DESC)`, `(organization_id, action, occurred_at DESC)` |

Every index is re-validated with `EXPLAIN (ANALYZE, BUFFERS)` against W1/W2 data in Phases 4, 7 and 8 (NFR-PERF-002).

## 5. DB roles and grants
| Role | Login | Privileges |
|---|---|---|
| `iotn_owner` | migrations and the platform CLI (bootstrap, resets: D-30) | owns schema and tables; subject to FORCE RLS like every other role |
| `iotn_app` | api/ingest/worker | `SELECT, INSERT, UPDATE, DELETE` on tenant tables (`INSERT, SELECT` on `audit_events`); `EXECUTE` on the `SECURITY DEFINER` helpers; `NOBYPASSRLS` |
| `iotn_platform` | ops.platform + reconciler pool | `BYPASSRLS`, read on tenant tables limited to the columns the platform needs; writes only to `organizations`, `invitations`, `outbox` (requeue), plus `INSERT` (never UPDATE/DELETE) on `audit_events` so platform actions are audited in the same transaction (migration 0008). **No access** to credential tables (`user_sessions`, `auth_throttle`, `user_mfa_totp`, `user_recovery_codes`, `mfa_enrollment_tokens`), `users.password_hash` or `invitations.token_hash` (Phase 2, F-6) |
| `iotn_definer` | **NOLOGIN** | `BYPASSRLS`; owns the `SECURITY DEFINER` lookups (`iotn_user_memberships`, `iotn_membership_for`, `iotn_invitation_by_token_hash`); `SELECT` only on the exact columns they read. Functions have a fixed `search_path`, and `EXECUTE` is granted to `iotn_app` only (D-27, P2-4). Created by `infra/postgres/init/02-definer-role.sh` |

**Phase 2 grant rule:** migration 0001's default privileges are broad, so each Phase 2 table first revokes them and then grants exactly what each role needs, often per column. For example, `iotn_app` cannot set `users.is_platform_admin` or `users.status`; account status and the platform flag change only through the CLI (D-30, AUTHZ_MODEL §3). `audit_events` is `INSERT, SELECT` for the app role, with an insert-only policy for org-less rows (D-28). The catalogue tests in `db/grants_catalog.py` check all of this.

## 6. Migration and test rules
- One Alembic migration per change. Each has a `downgrade` unless it is irreversible, in which case it is marked and needs approval (CLAUDE.md, destructive migrations).
- TimescaleDB objects (hypertables, caggs, policies) are created in migrations with explicit SQL.
- CI catalogue tests:
  1. every table with `organization_id` has RLS enabled and forced, plus the `org_isolation` policy;
  2. `iotn_app` with no `app.org_id` reads 0 rows from every tenant table;
  3. no tenant FK lacks `organization_id` in its column list;
  4. least-privilege grants and safe `SECURITY DEFINER` functions (`find_grant_violations`, `find_definer_violations`; Phase 2).
