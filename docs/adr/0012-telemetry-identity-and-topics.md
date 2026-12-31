# ADR-0012 — Telemetry identity, idempotency key and topic tenancy

- **Status:** **Accepted** (Phase 0 sign-off, 2026-12-30, D-17, D-18) · **Date:** 2026-12-30
- **Requirements:** FR-TEL-002/005/006, FR-IAM-004, NFR-REL-002. Detail in [MQTT_CONTRACT.md](../MQTT_CONTRACT.md)
- Recorded as an ADR to satisfy UR-5 ("keep all architecture decisions documented in ADRs"). It was previously stated only in the MQTT contract.

## Decision 1: idempotency key (D-17)
| Option | Pros | Cons |
|---|---|---|
| A. Device-supplied `msg_id` as dedup key | Standard | Devices reuse/reset IDs after reboot or firmware bugs, so real data could be dropped; requires a separate dedup table with its own retention |
| B. **Natural key `(device_id, metric_id, event_time)`** | Holds by construction (a sensor has one value per instant); enforced by the hypertable unique index; no extra table | Two genuinely different readings with identical millisecond timestamps collapse (first wins; conflict counted) |
| C. Content hash of the payload | Detects exact replays | Same reading re-encoded differently is not deduped; extra compute and storage |

**Proposed: B.** `msg_id` is required for tracing (logs, quarantine) but is not the key. Validation is **message-atomic**: a message is either fully accepted or quarantined. Partial acceptance would complicate dedup and confuse devices.

## Decision 2: topic tenancy (D-18)
| Option | Pros | Cons |
|---|---|---|
| A. `iotn/v1/{org_id}/{device_id}/telemetry` | Readable; broker could route by org | The org in the topic is device-controlled, so it must be re-validated anyway; leaks tenant ids to anything seeing topics; device moves between orgs change topics |
| B. **`iotn/v1/d/{device_id}/telemetry`**, tenant from the registry | Tenant derived server-side only (FR-IAM-004); per-device ACL is simple and exact | Ingest must look up the device (one cached indexed lookup) |

**Proposed: B.** The topic's device id is trusted only because the broker ACL lets exactly that authenticated device publish there (ADR-0002). This is verified by T-BRK-002.

## Consequences
- The hypertable unique index doubles as the main series-query index (ADR-0009 analysis), so there is no extra index.
- Devices must send monotonic, reasonably accurate timestamps. Clock skew > 5 min is quarantined.
