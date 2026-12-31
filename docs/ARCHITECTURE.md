# Architecture blueprint — IoT Nexus 2.0

- **Status:** Proposed (Phase 0) · **Baseline:** `ARCHITECTURE_v1.0_SOURCE.md` (candidate) · **Decisions:** [adr/](adr/README.md)

## 1. Summary
- **Shape:** a modular monolith (ADR-0001). One Python codebase and image, run as three process roles: `api`, `ingest` and `worker`.
- **State:** a single PostgreSQL 18 + TimescaleDB database holds all durable state (ADR-0004). It is the system of record and also carries the job outbox (ADR-0003).
- **Broker:** Eclipse Mosquitto with Dynamic Security authenticates devices and enforces per-device topic ACLs (ADR-0002).
- **Live updates:** the browser talks only to `api`, over REST and over a WebSocket fed by `LISTEN/NOTIFY` (ADR-0007).
- **Not used:** Redis and Kafka/Redpanda. No justified need at release-1 scale (DECISION_LOG D-3, D-15).

## 2. System context (C4 level 1)
```mermaid
flowchart LR
  user[Org users<br/>admin · engineer · operator · analyst]
  padmin[Platform administrator]
  dev[Devices / Simulator]
  smtp[SMTP server<br/>Mailpit locally]
  hook[Customer webhook endpoint]
  sys((IoT Nexus 2.0))
  user -- HTTPS REST + WebSocket --> sys
  padmin -- HTTPS --> sys
  dev -- MQTT 5 / TLS --> sys
  sys -- SMTP --> smtp
  sys -- HTTPS signed POST --> hook
```

## 3. Containers (C4 level 2)
```mermaid
flowchart TB
  subgraph Browser
    spa[React SPA<br/>TypeScript, TanStack Query]
  end
  subgraph Platform["IoT Nexus (Docker Compose locally)"]
    rp[Reverse proxy / Vite dev proxy<br/>same-site origin]
    api[api process<br/>FastAPI: REST /api/v1, /api/v1/ws]
    ingest[ingest process<br/>MQTT shared-sub consumer]
    worker[worker process<br/>outbox handlers + schedulers]
    broker[(Mosquitto 2<br/>dynamic-security)]
    db[(PostgreSQL 18 + TimescaleDB)]
  end
  dev[Devices / Simulator]
  spa --> rp --> api
  dev -- "publish iotn/v1/d/{id}/telemetry" --> broker
  broker -- "$share/ingest QoS1, manual ack" --> ingest
  ingest -- "tx: points + latest + outbox + NOTIFY" --> db
  worker -- "SKIP LOCKED claim" --> db
  api -- "RLS-scoped queries, LISTEN" --> db
  api -- "dynsec control (provision/rotate/disable)" --> broker
  worker -- "reconcile clients" --> broker
  worker -- SMTP / HTTPS --> ext[Email / Webhooks]
```

| Container | Tech | Owns | Scales | Failure impact |
|---|---|---|---|---|
| SPA | React/TS/Vite | UI state only | CDN/static | UI unavailable; no data impact |
| api | FastAPI/Uvicorn | REST, WS, OpenAPI, device provisioning orchestration | horizontally (stateless; WS sticky per connection) | Users cannot operate; ingestion continues |
| ingest | Python + paho-mqtt | Validation, dedup, persistence, quarantine | horizontally via MQTT shared subscription | Broker buffers (bounded); data delayed, not lost, until queue limit |
| worker | Python | Rule eval, incidents, notifications, offline detection, reconciliation, housekeeping | horizontally via `SKIP LOCKED` | Alerts/notifications delayed; outbox grows (alerted) |
| broker | Mosquitto 2 | Device sessions, ACLs, inbound queue | single node (v1) | **SPOF**: devices cannot publish; devices should buffer locally |
| db | PG18 + TimescaleDB | All durable state | vertical; read replica later | **SPOF**: everything degrades; ingest stops acking, broker buffers |

## 4. Components inside the backend (C4 level 3)
```
iotnexus/
  api/            # FastAPI app factory, routers (thin), deps (session, TenantContext), error mapping, ws gateway
  ingest/         # MQTT adapter (manual ack), batcher, pipeline: parse → validate → resolve device → persist
  worker/         # outbox runner, handler registry, schedulers
  identity/       # users, sessions, passwords, throttling, invitations          (service, repo, schemas)
  orgs/           # organisations, memberships, roles/permissions policy
  devices/        # devices, metric definitions, credentials, lifecycle FSM, BrokerAdmin port + Mosquitto adapter
  telemetry/      # contract models (MQTT v1), TelemetryStore, latest values, quarantine
  alerts/         # rules, rule-device state machine, incidents, RuleEvaluator seam
  notifications/  # channels, attempts, email + webhook senders, retry policy, SSRF guard
  analytics/      # bounded series queries, bucket routing, CSV export writer
  audit/          # append-only audit writer + query
  ops/            # health/readiness, metrics registry, platform admin (only user of iotn_platform pool)
  simulator/      # profiles, deterministic scenarios, publisher (shares telemetry contract models)
  db/             # engine/pools, RLS context hook, base models; migrations/ (Alembic)
```
Dependency rule (import-linter contract): `api|ingest|worker → domain modules → db`. Domain modules may call other domain modules **only through `<module>.service`**. Only `ops.platform` may import the `iotn_platform` pool.

## 5. Key sequences

### 5.1 Telemetry ingestion (happy path, duplicate, invalid)
```mermaid
sequenceDiagram
  participant D as Device
  participant B as Mosquitto
  participant I as ingest
  participant P as PostgreSQL
  participant A as api (LISTEN)
  D->>B: CONNECT user=device_uuid pass=secret
  B-->>D: CONNACK (dynsec verified)
  D->>B: PUBLISH QoS1 iotn/v1/d/{id}/telemetry
  B-->>D: PUBACK (broker stored)
  B->>I: deliver (shared sub, in-flight ≤ Receive Maximum)
  I->>I: size ≤16KiB, JSON parse, schema v1; device_id from topic (trusted only because broker ACL lets just that device publish there)
  I->>P: iotn_resolve_device(id) → org, state
  alt invalid / unknown metric / bad unit / time out of bounds / device not active
    I->>P: INSERT quarantined_messages(reason)
  else valid
    I->>P: BEGIN; set_config(app.org_id); INSERT points ON CONFLICT DO NOTHING RETURNING
    I->>P: UPSERT device_latest WHERE newer; UPDATE devices.last_seen
    I->>P: INSERT outbox(rule_eval) only if rows inserted; NOTIFY iotn_events; COMMIT
  end
  I-->>B: PUBACK (manual ack after commit)
  P-->>A: NOTIFY {org, device}
  A->>P: SELECT latest (RLS scoped)
  A-->>A: push to authorised WS subscribers
```
A duplicate (same device, metric, event time) inserts 0 rows → no outbox job, no notify, and `iotn_ingest_duplicates_total` is incremented. Its effect is idempotent (FR-TEL-005, AS-3).

### 5.2 Alert to notification
```mermaid
sequenceDiagram
  participant W as worker
  participant P as PostgreSQL
  participant N as Email/Webhook
  W->>P: claim outbox rule_eval (SKIP LOCKED)
  W->>P: load enabled rules for device+metric; set_config(app.org_id)
  W->>P: CAS update rule_device_state (ok→pending→firing)
  alt transition to firing and no open incident and not in cooldown
    W->>P: INSERT incident; INSERT outbox(notify)×channels; audit; NOTIFY; COMMIT
  else already open
    W->>P: UPDATE incident occurrence_count+1; COMMIT
  end
  W->>P: claim outbox notify
  W->>N: send (10 s timeout)
  alt success
    W->>P: notification_attempts(succeeded)
  else failure
    W->>P: attempts(failed), reschedule backoff … after max → dead
  end
```

### 5.3 Device provisioning (two-system write)
1. `api` inserts the device with `state='provisioning'` and the credential metadata, and commits.
2. `api` calls dynsec `createClient` + `createRole` + `addClientRole` with the plaintext secret (TLS/localhost only), then sets `state='active'` and commits. The secret goes in the response **once**.
3. If step 2 fails: the API returns 503 `broker_unavailable`. The device stays `provisioning`, and the user can retry "issue credentials". The reconciler removes broker clients without an active device. All steps are idempotent by device UUID.

## 6. Failure model
| Failure | Detection | Behaviour | Data outcome |
|---|---|---|---|
| Duplicate delivery (QoS1 redelivery, device retry) | unique (device, metric, event_time) | 0 rows inserted, metric++ | no duplicate points/incidents |
| Out-of-order / late event | event_time ≤ rule watermark | stored; latest not regressed; coalesced `rule_backfill` job replays stored data (ADR-0008 §3.4) | history correct; missed breaches become `detected_late` incidents, none silently lost |
| Malformed / oversized / unknown metric / wrong unit / clock skew | validation | quarantine with reason, ack | observable, not stored as telemetry |
| Poison message crashing the handler | exception in pipeline | message quarantined with `reason=processing_error`, ack; error logged without payload | no hot loop |
| DB outage | psycopg errors, `/readyz` fails | ingest stops acking and pauses consumption; broker queues up to `max_queued_messages` (then drops oldest, `$SYS` dropped counter alerted) | bounded loss only past broker queue limit |
| ingest crash | process exit | unacked messages redelivered by broker to another member / on restart | at-least-once; idempotent |
| worker crash mid-job | lease expiry | job reclaimed after `locked_until` | idempotent handlers |
| Broker outage | ingest disconnect, readiness | devices reconnect with backoff; ingest reconnects with persistent session | device-side buffering responsibility (documented) |
| Notification provider down | send error/timeout | bounded retries → `dead`; incident unaffected | incident preserved (FR-ALT-008) |
| WebSocket drop | client heartbeat | reconnect with backoff, REST snapshot | UI shows reconnecting/stale |
| Handler bug repeatedly failing | attempts == max | outbox `dead`, alert on `iotn_outbox_dead_total` | requeue after fix (audited) |
| Broker/DB credential drift | reconciler | disable orphans, drift metric | — |

## 7. Single points of failure (release 1, accepted pending approval)
| SPOF | Mitigation in v1 | Future option |
|---|---|---|
| PostgreSQL single instance | backups + restore drill; readiness gating | streaming replica + failover |
| Mosquitto single node | persistent volume; fast restart; devices reconnect | broker bridge/cluster (commercial EMQX or managed) |
| Single host (Compose) | documented as demo/staging only | multi-host target in Phase 9 |

## 8. Resource estimate (local, W1)
Expected footprint: postgres ~0.5–1 GB, mosquitto < 50 MB, api/ingest/worker ~150 MB each, Vite dev ~300 MB, mailpit < 50 MB. Total ≈ 2–2.5 GB of the 16 GB available. **These are estimates; Phase 1 records measured `docker stats`.**

## 9. Observability: metric catalogue (FR-OPS-004)
| Metric | Type | Labels |
|---|---|---|
| `iotn_mqtt_connected` | gauge | role |
| `iotn_ingest_messages_total` | counter | outcome=`accepted|duplicate|quarantined` |
| `iotn_ingest_quarantined_total` | counter | reason |
| `iotn_ingest_batch_seconds` | histogram | — |
| `iotn_ingest_e2e_lag_seconds` (ingested_at − event_time) | histogram | — |
| `iotn_ingest_inflight` | gauge | — |
| `iotn_broker_queued_messages`, `iotn_broker_dropped_total` (from `$SYS`) | gauge/counter | — |
| `iotn_outbox_pending`, `iotn_outbox_oldest_pending_seconds`, `iotn_outbox_dead_total` | gauge/counter | kind |
| `iotn_job_duration_seconds`, `iotn_job_failures_total` | histogram/counter | kind |
| `iotn_rule_evaluations_total`, `iotn_rule_backfill_jobs_total`, `iotn_rule_backfill_points_total`, `iotn_rule_late_incidents_total`, `iotn_incidents_opened_total`, `iotn_incidents_suppressed_total` | counter | severity |
| `iotn_notifications_total` | counter | channel_type, outcome |
| `http_requests_total`, `http_request_duration_seconds` | counter/histogram | route template, method, status class |
| `iotn_ws_connections`, `iotn_ws_messages_sent_total`, `iotn_ws_resync_total` | gauge/counter | — |
| `iotn_broker_reconcile_drift` | gauge | — |

No label carries an org id, device id or user id (cardinality and privacy). Per-tenant diagnostics come from the DB.

## 10. Requirement → component map
See [TRACEABILITY.md](TRACEABILITY.md). Every FR/NFR is mapped to a component, ADR and planned test.
