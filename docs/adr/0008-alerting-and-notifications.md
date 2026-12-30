# ADR-0008 — Alert evaluation and incident lifecycle

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-10). The anomaly-detection deferral is **Accepted** (D-16). Notification delivery is in [ADR-0013](0013-notification-delivery.md) (D-11). · **Date:** 2026-12-30 (rev. 2: late-telemetry evaluation added to meet C-10.6)
- **Requirements:** FR-ALT-001..006, FR-ALT-009, FR-TEL-005/006, NFR-REL-002, C-10.1–C-10.7

## Conditions of acceptance (user, 2026-12-30)
| # | Condition | Section |
|---|---|---|
| C-10.1 | Document and implement event-time vs ingestion-time evaluation | §3.1 |
| C-10.2 | Maximum accepted event lateness | §3.2 |
| C-10.3 | Duplicate event handling | §3.3 |
| C-10.4 | Alert recovery and hysteresis | §3.5 |
| C-10.5 | Device stale/offline behaviour | §3.6 |
| C-10.6 | **Late telemetry must not silently cause legitimate incidents to be missed** | §3.4 (this replaces rev. 1's "late events are not evaluated") |
| C-10.7 | Define the first-release limitations; document window-based and no-data rules as future capabilities | §5, §6 |

## 1. Context
Threshold rules must define window/sampling, missing-data and recovery behaviour, deduplication and storm control (FR-ALT-003/004). Input is at-least-once and possibly out of order (ADR-0003, ADR-0012). Devices may buffer readings while offline and flush them later. Deterministic rules must work without ML (FR-ALT-009).

## 2. Options: evaluation model
| Option | How | Pros | Cons |
|---|---|---|---|
| E1. **Event-driven state machine** | each newly persisted message enqueues `rule_eval`; per-(rule, device) state advances on event time | seconds of latency; cost ∝ data arriving; duplicates free | needs an explicit late-data path; no window averages / "no data" without a second mechanism |
| E2. Scheduled window evaluation | every N s, query each rule's aggregate over its window | averages and "no data" natural; robust to ordering | latency ≥ interval; DB cost ∝ rules × devices × frequency even when idle |
| E3. Rollup-driven | evaluate 1-minute aggregates after refresh | cheap | 1–2 min latency; rollups have no RLS |
| E4. External engine (Alertmanager, Kapacitor, Flink) | push metrics out | mature | new infrastructure (UR-4); tenant isolation rebuilt elsewhere |

**Decision: E1 (live path) + a replay-based late path built on stored telemetry** (§3.4), behind a `RuleEvaluator` interface so E2-style rules can be added later.

### Rule model
`alert_rules`:
- `organization_id`, `name`;
- `scope`: one device **or** a tag, resolved at evaluation time;
- `metric_key`, `operator` ∈ {`>`,`>=`,`<`,`<=`}. No float equality; booleans are expressed as `>= 1` / `< 1`;
- `threshold`, optional `clear_threshold` (must be on the safe side of `threshold`);
- `duration_seconds` (0 = fire on first breach);
- `severity`;
- `cooldown_seconds` (default 300), `auto_resolve` (default false);
- `enabled`, `version`.

## 3. Evaluation semantics

### 3.1 Event time vs ingestion time (C-10.1)
| Concern | Clock used |
|---|---|
| Ordering of samples, breach start, `duration` measurement, hysteresis clearing | **event time** (`ts` sent by the device, validated: ≤ now + 5 min, ≥ now − 7 d) |
| Incident `breach_started_at` / `breach_ended_at` | event time |
| Incident `opened_at` (when the platform detected it), notification timestamps, `detected_late` flag | ingestion/processing time |
| Device staleness/offline (§3.6), `last_seen_at` | **ingestion time** (receipt), so a device with a wrong clock cannot appear "online" |

Both times are shown in the UI and the webhook payload (PRP: "distinguish event time from ingestion time").

### 3.2 Maximum accepted lateness (C-10.2)
- **7 days**, the same as the ingest late-arrival bound (MQTT_CONTRACT §5). Any sample accepted into storage is eligible for evaluation.
- Older samples are quarantined with reason `too_old`. They are never silently dropped: they are counted, visible in the quarantine view (`quarantine.read`) and alertable through `iotn_ingest_quarantined_total{reason="too_old"}`.
- The bound is configurable (`IOTN_MAX_EVENT_LATENESS`). Lowering it reduces the late-evaluation window and is recorded as a configuration change.

### 3.3 Duplicate handling (C-10.3)
- A duplicate sample `(device, metric, event_time)` inserts nothing, so it creates no evaluation job and no incident (ADR-0012).
- Replays (§3.4) are deterministic and idempotent. A late-detected incident is keyed by the unique `(rule_id, device_id, breach_started_at)`, so re-running a replay cannot create a second incident.
- At most one non-resolved incident per (rule, device) (partial unique index). Repeated firing increments `occurrence_count`.

### 3.4 Live path and late path (C-10.6)
**Watermark.** `rule_device_state.last_event_time` is the newest event time evaluated by the live path for that rule and device.

**Live path** (`event_time > watermark`):
- state machine `ok → pending` (breach; `pending_since = event_time`) → `firing` (when `event_time − pending_since ≥ duration`) → `ok` (value crosses `clear_threshold`, or `threshold` if unset);
- firing opens an incident, or adds an occurrence to the open one.

**Late path** (`event_time ≤ watermark`, within the 7-day bound). This includes buffered data flushed by a reconnecting device and small reorderings between concurrent workers.
1. The sample is persisted as usual. Ingest enqueues one **`rule_backfill`** job per (device, metric), using an outbox `dedupe_key`: a pending job for the same key has its time window *widened* instead of a new job being queued.
2. The handler loads the stored points for that device and metric in `[window_start − max_rule_duration, window_end + max_rule_duration]`, ordered by event time. It replays them through a **fresh** instance of the same state machine for each applicable enabled rule. The rule definitions are the current ones; see limitation L-4.
3. Each **breach interval** found, `[breach_started_at, breach_ended_at | open]`, is reconciled with existing incidents for (rule, device):
   - if it overlaps an existing incident (any state): no new incident; an `incident_event` `late_breach_confirmed` is recorded if new information was found;
   - if no incident overlaps and no open incident exists: create an incident with `detected_late = true`, `breach_started_at` (event time) and `opened_at` (now). If the breach has already ended, `condition_cleared_at` is set too. It still needs operator review unless `auto_resolve` is on;
   - if no incident overlaps but another incident for this rule and device is currently open: record `late_breach_detected` (with interval and peak value) on the open incident and increment `occurrence_count`. Only one open incident is allowed per (rule, device);
   - if the interval falls inside the cooldown after a resolved incident: record `late_breach_detected` on that incident and increment `iotn_incidents_suppressed_total`. It is visible on the incident and not lost.
4. Late-detected incidents notify like any other. The payload carries `detected_late: true` and both timestamps.
5. Observability:
   - `iotn_rule_backfill_jobs_total`;
   - `iotn_rule_late_incidents_total`;
   - `iotn_rule_backfill_points_total`;
   - backfill job latency histogram.

The live state (`rule_device_state`) is **not** rewritten by the late path. Live and late evaluation never fight over the same row.

### 3.5 Recovery and hysteresis (C-10.4)
- Clearing requires a sample past `clear_threshold`. Example: fire `> 80`, clear `< 75`. Values in the dead band keep the current state, which prevents flapping.
- On clear, the incident gets `condition_cleared_at` and `breach_ended_at`. With `auto_resolve=false` (default) an operator resolves it. With `auto_resolve=true` the system resolves it (actor = system, audited).
- Cooldown (default 300 s, event time) after resolution: re-firing within the cooldown is recorded on the previous incident instead of opening a new one.
- Rule edits (threshold/operator/duration) bump `version` and reset live states to `ok`. Open incidents stay open with an `incident_event` noting the edit.

### 3.6 Device stale/offline behaviour (C-10.5)
- `connectivity` is derived from ingestion time:
  - `online`: last receipt ≤ 2 × `expected_interval_s` ago;
  - `stale`: > 2×;
  - `offline`: > 3× (default interval 20 s, so stale at 40 s and offline at 60 s);
  - `never_seen` before the first message.
- A scheduler job in `worker` evaluates it every 10 s, using an advisory lock so only one runner is active. It writes `device_status_events` (durable, replayable per ADR-0007 C-9.4) and pushes live updates.
- While a device is stale/offline:
  - **rule states are held** (no transitions from silence);
  - open incidents stay open and are **not** auto-resolved;
  - the UI marks the incident's device as offline.
- When the device returns and flushes buffered samples, those arrive late and are evaluated by the late path (§3.4). Breaches that happened while it was offline are detected.
- Release 1 shows offline status and history, but **does not raise an incident or notification for "device offline"**. That is the future no-data/offline rule type (§6, limitation L-1).

## 4. Incidents and storm control
- One non-resolved incident per (rule, device).
- Lifecycle `open → acknowledged → resolved` and `open → resolved`. Every transition is validated, permission-checked and audited (actor, from, to, note) (FR-ALT-006).
- Incident creation and notification jobs commit in one transaction (ADR-0013).
- Storm control combines deduplication, occurrence counting and cooldown. Suppressed triggers are counted and attached to the incident they were folded into.

## 5. First-release limitations (C-10.7)
| Id | Limitation | Impact | Mitigation in release 1 |
|---|---|---|---|
| L-1 | No "no data" / device-offline alert rules | offline devices do not page anyone | connectivity is visible in fleet, dashboard and device views; durable status history; future rule type F-2 |
| L-2 | No window-aggregate rules (e.g. "5-min average > X") | noisy signals need `duration` + hysteresis instead | `duration` + `clear_threshold`; future rule type F-1 |
| L-3 | Samples older than the 7-day bound are not evaluated | very long device outages lose alerting on the oldest buffered data | quarantined as `too_old`: counted, visible, alertable on the metric |
| L-4 | Late samples are evaluated against the **current** rule definition, not the one in force at the sample's event time | a rule edited after the fact applies to late data | rule edits audited; incident records rule version used |
| L-5 | Live path ignores late *non-breaching* samples inside a live `pending` window (could fire where complete data would not) | rare false positive under heavy reordering | late path records `late_breach_confirmed` or the operator sees the full series; reordering measured in Phase 4 |
| L-6 | Tag-scoped rules use current tags; historical tag membership is not reconstructed | moving a device between tags changes rule applicability immediately | tag changes audited |
| L-7 | Single comparison per rule (no AND/OR across metrics) | composite conditions need several rules | future F-3 |
| L-8 | Per-rule notification routing not supported (severity-based routing only) | all matching channels get all incidents ≥ their min severity | ADR-0013 `min_severity` |

## 6. Future capabilities (documented, not built)
- **F-1** window-aggregate rules (avg/min/max/percentile over a window, via E2 scheduled evaluation on raw or 1-minute data);
- **F-2** no-data / device-offline rules;
- **F-3** composite (multi-metric) conditions;
- **F-4** per-rule notification routing and escalation policies;
- **F-5** anomaly detection (D-16: only after reliable telemetry and a baseline evaluation, via a new ADR);
- **F-6** retroactive re-evaluation after a rule edit, on explicit user request.

Each needs its own ADR before implementation.

## 7. Anomaly detection (FR-ALT-009): Accepted deferral (D-16)
Threshold rules work without ML. The `RuleEvaluator` seam is the integration point for F-5.
