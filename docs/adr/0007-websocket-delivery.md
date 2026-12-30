# ADR-0007 — Real-time delivery: WebSocket with PostgreSQL LISTEN/NOTIFY fan-out

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-9) · **Date:** 2026-12-30
- **Requirements:** FR-RT-001..006, FR-IAM-005, NFR-SCALE-001, ARCH §10, C-9.1–C-9.4

## Conditions of acceptance (user, 2026-12-30)
| # | Condition | How it is met | Tests |
|---|---|---|---|
| C-9.1 | PostgreSQL notifications are **wake-up signals, not durable event storage** | NOTIFY payloads carry only ids and a kind. Nothing is derived from a NOTIFY except "re-read this from the DB". Losing any NOTIFY loses no data | T-RT-006, T-RT-009 |
| C-9.2 | REST/database is the **authoritative source of truth** | every pushed frame is built from a tenant-scoped DB read at push time; clients treat frames as hints and reconcile by entity `version`/`updated_at` | T-RT-006 |
| C-9.3 | Reconnection, resubscription, missed-event recovery, authorisation checks | client backoff + resubscribe (WEBSOCKET_CONTRACT §5); per-subscribe authorisation and 60 s revalidation (§3); **recovery protocol** below | T-RT-002/003/004/007/008 |
| C-9.4 | Disconnected clients recover the latest state **without losing critical updates** | "Critical updates" = incident lifecycle changes and device state/connectivity changes. Both are written durably (`incident_events`, `device_status_events`) and replayable via `since` cursors. Telemetry intermediate values are not replayed over the socket; they are always available via the history API | T-RT-008 |

### Missed-event recovery protocol (C-9.3, C-9.4)
1. Every server frame carries `server_ts`: the DB `occurred_at`/`updated_at` of the change it reports. The client stores the highest `server_ts` it has applied (`cursor`) per org.
2. On reconnect, on `resync_required`, or when a `seq` gap is detected, the client:
   - (a) re-subscribes;
   - (b) fetches the REST snapshot (latest device states, latest values, open incidents);
   - (c) fetches the **durable change feeds** `GET /orgs/{org}/incident-events?since=<cursor − 5 s>` and `GET /orgs/{org}/device-status-events?since=<cursor − 5 s>` (keyset-paginated, oldest first). The 5 s overlap absorbs commit-order skew between transactions; events are applied idempotently by event id.
3. This catches changes that **started and finished while the client was away**, such as an incident opened and resolved during a disconnect. A snapshot alone would miss them. The UI shows a "While you were disconnected" summary.
4. Bounds:
   - a feed request returns ≤ 1,000 events per page;
   - if the gap exceeds 24 h or 10,000 events, the client shows the snapshot plus a link to the incident/audit views filtered by the gap's time range, rather than replaying everything;
   - feed retention equals the table retention (DATA_MODEL), far longer than any reconnect gap.
5. When the server's LISTEN connection drops, it reconnects and then sends `resync_required{reason:"server_listener_gap"}` to every socket on that instance, because NOTIFYs during the gap are lost by design (C-9.1).

## Context
The UI needs three live feeds: device connectivity/state, latest telemetry per device, and incident lifecycle changes. Constraints:
- updates must not bypass persistence or authorisation (FR-RT-006);
- subscriptions are tenant-scoped and resource-authorised (FR-RT-003);
- the UI must show stale/disconnected/reconnecting states (FR-RT-004);
- there may be several `api` instances;
- no new infrastructure without a demonstrated requirement (UR-4).

The question has two parts: **(1) the browser transport** and **(2) how events reach whichever `api` instance holds the browser's connection.**

## Options: browser transport
| Option | How it works | Pros | Cons |
|---|---|---|---|
| T1. **WebSocket** (`/api/v1/ws`) | One bidirectional socket; client sends `subscribe`/`unsubscribe` | Dynamic subscriptions on one connection; per-subscription authorisation and error frames; heartbeat both ways; native in FastAPI/Starlette (no dependency) | We implement reconnect/backoff and resume ourselves; WS is sometimes blocked by corporate proxies; sticky connection per instance |
| T2. Server-Sent Events | One HTTP stream per subscription set; server→client only | Simple; browser auto-reconnect with `Last-Event-ID`; plain HTTP (proxy-friendly); good with HTTP/2 | Changing subscriptions means reopening the stream or out-of-band REST calls; on HTTP/1.1 browsers cap ~6 connections per origin; needs a small dependency (`sse-starlette`) or a hand-rolled stream |
| T3. Short/long polling | Client polls REST every N s | No new protocol; trivially authorised | Latency = poll interval; load scales with clients × interval, not with change rate; poor fit for the ≤ 2 s target |
| T4. Browser ↔ MQTT over WebSockets | Browser subscribes to broker topics | No fan-out code | **Bypasses API authorisation and persistence** (violates FR-RT-003/006); exposes broker to browsers; needs per-user broker ACLs. **Rejected** |
| T5. Managed realtime (Pusher, Ably, …) | Third-party fan-out | No fan-out code | **Paid**, sends tenant data to a third party, needs approval; rejected for release 1 |

## Options: cross-instance fan-out
| Option | Pros | Cons |
|---|---|---|
| F1. **PostgreSQL `LISTEN/NOTIFY`** | Zero new services; NOTIFY is transactional (sent only on COMMIT), so only committed data is announced; payload limit forces "IDs only", which keeps all data on the authorised read path | At-most-once (missed while the listener reconnects); 8,000-byte payload limit; at high rates NOTIFY takes a global lock at commit (serialises committing transactions); `LISTEN` needs a dedicated session-mode connection (bypasses PgBouncer transaction pooling) |
| F2. Redis pub/sub | Fast; well known | +1 service (UR-4 needs a demonstrated requirement); also at-most-once; dual write (DB commit + publish) can announce uncommitted data or miss committed data |
| F3. Poll the DB for changes (`updated_at > cursor`) per instance | No NOTIFY limits | Constant DB load even when idle; latency = poll interval |
| F4. Single api instance (no fan-out) | Simplest | Blocks horizontal scaling (NFR-SCALE-001) |

## Decision (proposed)
**T1 + F1**: a WebSocket gateway in `api`, fed by PostgreSQL `LISTEN/NOTIFY`, with **REST as the source of truth**. Full contract in [WEBSOCKET_CONTRACT.md](../WEBSOCKET_CONTRACT.md).

- **Handshake:**
  - session cookie authentication;
  - `Origin` allowlist (anti cross-site WebSocket hijacking);
  - subprotocol `iotn.v1`;
  - session re-validated every 60 s (close `4401` on revocation).
- **Authorisation on every `subscribe`:** membership + permission + resource ownership. Unauthorised and nonexistent resources both get `not_found` (FR-IAM-006). Membership is re-checked every 60 s, and a revoked membership drops its subscriptions (T-RT-007).
- **Fan-out path:**
  1. `ingest`/`worker` issue `NOTIFY iotn_events '{"o":org,"k":kind,"id":resource}'` inside their transaction, **one per batch with coalesced ids**.
  2. Each `api` holds one dedicated LISTEN connection.
  3. On a notification, it reads current state in a tenant-scoped (RLS) transaction and pushes to matching subscribers.
- **Backpressure:**
  - per-connection queue of 256 frames;
  - telemetry coalesced to ≤ 1 frame per 250 ms per device;
  - on overflow, drop and send `resync_required`.
- **Correctness:** live updates are an optimisation. On subscribe, on reconnect and on `resync_required`, the client refetches the REST snapshot. Missed NOTIFYs (listener reconnect) trigger `resync_required(server_restart)` to all sockets on that instance.

## Trade-offs accepted
- Live delivery is **at-most-once**. Completeness comes from REST snapshots, and the UI shows freshness explicitly.
- We own reconnect/backoff logic in the client (~100 lines + tests) instead of the browser's SSE auto-reconnect.
- NOTIFY commit serialisation is a known scaling limit. Its mitigation (batching) is built in, and its threshold is measured in SP-3/Phase 8.

## Why not SSE (the strongest alternative)
SSE would also meet the requirements. WebSocket wins on two concrete points:
- users change subscriptions as they navigate (fleet → device → incidents) on one connection, with per-subscription error frames;
- the same authorisation code path handles every subscription change.

If corporate-proxy WebSocket blocking becomes a real problem, an SSE fallback can reuse the same fan-out and authorisation layer.

## Consequences
- One extra DB connection per `api` instance (LISTEN). That connection must bypass any transaction-mode pooler.
- The `api` instance holding a socket keeps it; scaling `api` needs connection-aware load balancing (no sticky sessions needed for REST).

## Migration trigger (UR-4)
Move fan-out to Redis pub/sub or NATS only if Phase 8 measurements show NOTIFY limits the ingest commit rate, or the listener cannot keep up at the target subscriber count. That would need a new ADR with evidence.
