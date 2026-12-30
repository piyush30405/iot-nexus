# MQTT ingestion contract — v1

- **Status:** Proposed (Phase 0) · **Broker:** Mosquitto 2 + Dynamic Security (ADR-0002) · **Requirements:** FR-TEL-001..008, FR-TEL-011, FR-DEV-006
- This contract is versioned separately from the REST API. A breaking change requires a new topic version (`iotn/v2/...`) and a payload `v` bump. Both versions are accepted in parallel during migration.

## 1. Connection
| Item | Value |
|---|---|
| Protocol | MQTT 5.0 (3.1.1 accepted for devices; shared-subscription consumers require 5.0) |
| Listener | local: `127.0.0.1:1883` (plain, dev only); deployed: `:8883` TLS 1.2+ **only** |
| Client id | device UUID (equals username); a mismatch is refused by dynsec |
| Username / password | device UUID / secret issued once by the API |
| Keepalive | 60 s recommended (max 300) |
| Session | devices: clean start allowed; consumers: clean start = false, session expiry 86,400 s |
| Retained messages | **disabled** broker-wide (`retain_available false`) |
| Max packet size | 16,384 bytes (broker-enforced, re-checked in `ingest`) |
| QoS | telemetry: **QoS 1** (QoS 0 accepted but not recommended; QoS 2 downgraded to 1 by subscription). QoS gives transport-level at-least-once only. Business idempotency is application-level (§6) |
| Reconnect | device: exponential backoff 1 s → 60 s with jitter; on `Bad username or password` stop and surface an error (credential rotated/revoked) |

## 2. Topics
| Topic | Direction | ACL | Purpose |
|---|---|---|---|
| `iotn/v1/d/{device_id}/telemetry` | device → platform | publish: that device only | measurements |
| `iotn/v1/d/{device_id}/status` | device → platform | publish: that device only | optional birth/will (`online`/`offline`) |
| `$share/ingest/iotn/v1/d/+/telemetry` (and `/status`) | broker → ingest | subscribe: `iotn-ingest` only | load-shared consumption |
| `$CONTROL/dynamic-security/v1` | api/worker ↔ broker | `iotn-admin` only | provisioning |

`{device_id}` is the device UUID. **The topic carries no organisation id.** The tenant is derived server-side from the device registry. The topic's device id is trusted only because the broker ACL lets exactly that authenticated device publish there. Devices have **no subscribe permission** (no commands in v1).

## 3. Telemetry payload v1 (`application/json`, UTF-8)
```json
{
  "v": 1,
  "msg_id": "01J9Z8Q4N2W5Y7X3K6M1P0R8TS",
  "ts": "2026-12-30T10:15:30.250Z",
  "metrics": [
    { "k": "temperature", "v": 21.75 },
    { "k": "pressure",    "v": 101.3, "u": "kPa" },
    { "k": "door_open",   "v": false }
  ]
}
```

| Field | Rule |
|---|---|
| `v` | required, integer, must be `1` |
| `msg_id` | required, string 1–64 chars `[A-Za-z0-9_-]`; device-generated (ULID/UUID recommended); traceability only, **not** the dedup key |
| `ts` | required, RFC 3339 with explicit `Z` or offset, millisecond precision max; converted to UTC. This is **event time**; ingestion time is assigned by the server |
| `metrics` | required, 1–50 items; keys unique within the message |
| `metrics[].k` | required, matches an **enabled** metric definition of this device (`^[a-z][a-z0-9_]{0,63}$`) |
| `metrics[].v` | required; number (finite, no NaN/±Inf) for `float` metrics; boolean for `bool` metrics (stored as 1.0/0.0) |
| `metrics[].u` | optional; if present it must equal the definition's canonical UCUM unit. **No unit conversion** in v1 |
| Unknown top-level fields | rejected (`additionalProperties: false`), to catch client bugs early |

A JSON Schema file (`contracts/mqtt/telemetry.v1.schema.json`) is generated from the Pydantic model in Phase 4 and published with the docs. The simulator uses the same model.

## 4. Status payload v1 (optional)
`{"v":1,"state":"online"|"offline","ts":"…"}`. Devices may set it as the MQTT Will (with `retain=false`). Connectivity is derived primarily from `last_seen_at` (PRD §5 thresholds). Status messages only accelerate the transitions.

## 5. Validation and quarantine (FR-TEL-004)
Validation is **message-atomic**: either every metric in a message is accepted, or the whole message is quarantined. Quarantined messages are acked (they must not block the queue), stored in `quarantined_messages` for 7 days with a reason code, and counted per reason.

| Reason code | Condition |
|---|---|
| `payload_too_large` | > 16,384 bytes |
| `invalid_json` / `invalid_encoding` | not UTF-8 JSON |
| `schema_violation` | fails schema v1 (detail lists the first JSON pointer only) |
| `unsupported_version` | `v` ≠ 1 |
| `device_unknown` / `device_not_active` | registry lookup fails or state ≠ `active` |
| `unknown_metric` / `metric_disabled` | key not defined or disabled for this device |
| `type_mismatch` / `unit_mismatch` | value type or unit differs from the definition |
| `out_of_range` | outside `min_valid`/`max_valid` when defined |
| `too_old` | `ts` < now − 7 days (late-arrival bound) |
| `clock_skew` | `ts` > now + 5 minutes |
| `processing_error` | unexpected exception (poison message); logged with message id, never with the payload |

## 6. Duplicates, ordering and late data (FR-TEL-005/006)
- **Duplicate:** an existing `(device_id, metric_id, event_time)` → not inserted, no rule evaluation, no live push; counted.
- **Ordering:** none guaranteed across messages. Per-device processing order is not guaranteed with several consumers. Correctness never relies on arrival order:
  - history is keyed by event time;
  - "latest value" only moves forward in event time;
  - rule evaluation skips events older than its state watermark (ADR-0008).
- **Late data:** accepted up to 7 days old (the maximum accepted lateness, ADR-0008 §3.2). It appears in history, continuous aggregates are refreshed over that window, and it is **evaluated for alerts by the late path** (replay of stored data; ADR-0008 §3.4). Incidents found this way are flagged `detected_late`. Data older than 7 days is quarantined as `too_old`: counted and visible, never silently dropped.

## 7. Backpressure and limits (FR-TEL-011)
| Limit | Value |
|---|---|
| Consumer in-flight (Receive Maximum) | 1,000 per ingest instance |
| Batch size / linger | 500 messages / 200 ms |
| Broker `max_queued_messages` per session | 100,000 (beyond this the broker drops; `$SYS` counter exported and alerted) |
| Per-device publish rate | not enforced by Mosquitto in v1; ingest tracks `iotn_ingest_device_rate` and flags devices exceeding 10 msg/s (documented limitation) |

## 8. Credential rotation
1. The API issues a new secret (shown once) and updates the broker client password.
2. The device's existing session is disconnected.
3. The device must reconnect with the new secret. There is no overlap window in v1.
