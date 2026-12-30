# Real-time WebSocket contract — v1

- **Status:** Proposed (Phase 0) · **Decision:** ADR-0007 · **Requirements:** FR-RT-001..006, FR-IAM-005/006

## 1. Handshake
- `GET /api/v1/ws`, upgraded to WebSocket, same origin as the SPA.
- Authentication: the `__Host-iotn_session` cookie. If it is missing or invalid, the upgrade is refused with HTTP 401.
- `Origin` must be in `IOTN_ALLOWED_ORIGINS`, otherwise HTTP 403 (anti-CSWSH).
- Subprotocol: `iotn.v1` (`Sec-WebSocket-Protocol`). Unknown versions are refused.
- The client must send its first `subscribe` within 30 s of connecting, or the server closes with code `4408`.

## 2. Envelope
Every frame is UTF-8 JSON text, at most 64 KiB inbound.
```json
{ "v": 1, "type": "<type>", "id": "<client correlation id, optional>", "data": { } }
```

### Client → server
| type | data | Notes |
|---|---|---|
| `subscribe` | `{ "org_id": "…", "topic": "org.devices" }` | device status changes for the org (`device.read`) |
| `subscribe` | `{ "org_id": "…", "topic": "device.telemetry", "device_id": "…" }` | latest values for one device (`telemetry.read`) |
| `subscribe` | `{ "org_id": "…", "topic": "org.incidents" }` | incident lifecycle changes (`incident.read`) |
| `unsubscribe` | `{ "subscription_id": "…" }` | |
| `pong` | `{}` | reply to `ping` |

### Server → client
| type | data |
|---|---|
| `subscribed` | `{ "subscription_id", "topic", "snapshot_required": true }`: the client then fetches the REST snapshot |
| `error` | `{ "code", "message" }`. Codes: `not_found` (unauthorised **or** nonexistent; never distinguishes the two), `forbidden_topic`, `limit_exceeded`, `invalid_message`, `unsupported_version` |
| `device.status` | `{ "subscription_id", "seq", "device_id", "connectivity", "state", "last_seen_at" }` |
| `telemetry.latest` | `{ "subscription_id", "seq", "device_id", "values": [ { "metric_key", "value", "unit", "event_time", "ingested_at" } ] }` |
| `incident.changed` | `{ "subscription_id", "seq", "incident_id", "state", "severity", "device_id", "rule_id", "occurrence_count", "updated_at" }` |
| `resync_required` | `{ "subscription_id" \| null, "reason": "overflow" \| "server_restart" }`: refetch via REST |
| `ping` | `{ "t": "<server time>" }` every 20 s |

`seq` increases monotonically per subscription. A gap means the client missed a frame and should refetch.

## 3. Authorisation rules
- On every `subscribe`, the server checks:
  - (a) an active membership in `org_id`;
  - (b) the topic's permission (see [AUTHZ_MODEL.md](AUTHZ_MODEL.md));
  - (c) that the resource belongs to that org.

  Failure on any check → `error: not_found`.
- Pushed data is always read from the DB inside a tenant-scoped transaction (RLS applies). NOTIFY payloads carry only identifiers (FR-RT-006).
- Every 60 s the server re-validates the session and each subscription's membership. Revoked membership → that subscription gets `error: not_found` and is removed. Revoked session → close with code `4401`.

## 4. Limits and close codes
| Limit | Value | On breach |
|---|---|---|
| Connections per user | 10 | oldest connection closed with `4429` |
| Subscriptions per connection | 100 | `error: limit_exceeded` |
| Outbound queue per connection | 256 frames | drop queued deltas, send `resync_required` |
| Telemetry coalescing | ≤ 1 frame / 250 ms per device per connection | latest wins |
| Missed pongs | 2 | close with `1011` |

Close codes: `4401` session invalid, `4403` origin/permission, `4408` subscribe timeout, `4429` too many connections, `1001` server shutdown (client should reconnect).

## 4a. Server timestamps and recovery (ADR-0007 C-9.1–C-9.4)
- Every event frame also carries `server_ts`: the DB `updated_at`/`occurred_at` of the reported change. The client keeps the highest applied `server_ts` per org as its **cursor**.
- NOTIFY is only a wake-up signal. Frames are hints built from DB reads. REST and the DB are authoritative.
- Recovery after a reconnect, `resync_required` or a `seq` gap:
  1. re-subscribe;
  2. REST snapshot;
  3. durable change feeds `GET /orgs/{org}/incident-events?since=` and `GET /orgs/{org}/device-status-events?since=` from `cursor − 5 s`, applied idempotently by event id;
  4. a gap > 24 h or > 10,000 events shows the snapshot + filtered history links instead of replaying.
- `resync_required` reasons: `overflow`, `server_restart`, `server_listener_gap`.

## 5. Client reconnection behaviour (FR-RT-004)
- Backoff 1 s, 2 s, 4 s … capped at 30 s, with full jitter. Reset after 60 s of a stable connection.
- UI states:
  - `connected`;
  - `reconnecting (attempt n, next in s)`;
  - `disconnected` (after 5 failed attempts; manual retry button);
  - per-widget `stale` when the last update is older than 2 × the device's expected interval.
- After reconnecting, the client runs the §4a recovery (re-subscribe → snapshot → change feeds) before applying new deltas. Changes that started and ended during the disconnect are shown in a "While you were disconnected" summary.
- On `4401` the client goes to the login page. It does not retry.
