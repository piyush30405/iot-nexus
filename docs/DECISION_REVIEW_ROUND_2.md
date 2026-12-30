# Phase 0 — Outstanding decision review (round 2)

> **Outcome (2026-12-30):** D-9, D-10, D-11, D-14 and D-15 were approved with conditions, and D-12 provisionally (see DECISION_LOG). This document is kept as the review record. **Where it conflicts with the accepted ADRs, the ADRs govern.** In particular, the D-10 statement that "late/out-of-order events are stored but never raise alerts" is **superseded**: under condition C-10.6, late telemetry is evaluated by the replay-based late path (ADR-0008 rev. 2 §3.4). The D-15 description of rate limiting is refined by C-15.1 (shared enforcement of security-critical limits, ADR-0015). The D-12 plan to load-test W2 "in bounded runs (2 h)" on this machine is superseded by C-12.7: no full W2 load test locally; only the MX-1 storage measurement and scaled, disk-guarded runs (ADR-0009 §3.5, §8).

- **Date:** 2026-12-30 · **Requested by the user for:** D-9, D-10, D-11, D-14, D-15 (none of them Accepted), plus the D-12 implications.
- Each section is self-contained. The full option tables are in the linked ADR. All five recommendations respect UR-4: no new infrastructure.

---

## D-9 — Real-time delivery ([ADR-0007](adr/0007-websocket-delivery.md))
**What is decided:**
- how live updates reach browsers: device status, latest telemetry, incident changes;
- how events reach whichever `api` instance holds a browser connection.

| Alternative | Verdict | Key trade-off |
|---|---|---|
| **WebSocket + Postgres LISTEN/NOTIFY, REST snapshot as truth** | **Recommended** | One connection with dynamic subscriptions and per-subscription authorisation; NOTIFY is transactional (only committed data is announced) and needs no new service. Cost: we own reconnect logic; delivery is at-most-once (REST snapshot covers gaps); NOTIFY has a commit-lock throughput limit at high rates |
| Server-Sent Events | Strong runner-up | Simpler and proxy-friendly with built-in browser reconnect, but changing subscriptions means reopening streams or REST side-calls; HTTP/1.1 caps ~6 streams per origin |
| Polling | Rejected | Latency = poll interval; load scales with clients, not with changes; misses the ≤ 2 s target |
| Browser ↔ MQTT over WebSockets | Rejected | Bypasses API authorisation and persistence (violates FR-RT-003/006) |
| Redis pub/sub fan-out | Not now | New service (UR-4); still at-most-once; dual-write risk |
| Managed realtime (Pusher/Ably) | Rejected | Paid; tenant data leaves our boundary |

**Recommendation:** approve WebSocket + LISTEN/NOTIFY. **If rejected in favour of SSE:** the fan-out, authorisation and REST snapshot design is unchanged; only the gateway and client transport change (Phase 5 scope about the same).

---

## D-10 — Alert evaluation ([ADR-0008](adr/0008-alerting-and-notifications.md))
**What is decided:** how threshold rules are evaluated (windowing, missing data, recovery, late data), how incidents are deduplicated, and how alert storms are controlled.

| Alternative | Verdict | Key trade-off |
|---|---|---|
| **Event-driven state machine per (rule, device)** on each newly stored message | **Recommended** | Seconds of latency; cost follows data volume; duplicates cost nothing. Cannot express window *averages* or "no data" rules in release 1 (seam left for them) |
| Scheduled window queries (every N s) | Later addition | Handles averages and "no data" naturally and is robust to ordering, but latency ≥ interval and DB cost ∝ rules × devices even when idle |
| Evaluate on 1-minute rollups | Rejected | 1–2 min latency; rollups have no RLS |
| External engine (Alertmanager, Kapacitor, Flink) | Rejected | New infrastructure; tenant isolation rebuilt elsewhere; label cardinality/privacy issues |

**Semantics you would be approving:**
- operators `>`, `>=`, `<`, `<=` (no float equality);
- the condition must hold continuously for `duration`;
- hysteresis via `clear_threshold`;
- **missing data holds state** (device silence shows as stale/offline instead);
- **late/out-of-order events are stored but never raise alerts**;
- one open incident per rule×device, with an occurrence counter;
- cooldown (default 5 min) after resolve;
- manual resolve by default (`auto_resolve` optional);
- rule edits reset evaluation state.

**Recommendation:** approve. **Main risk if approved:** users may expect "average over 5 min" rules. That is explicitly a later rule type, not a silent gap.

---

## D-11 — Notification channels and delivery ([ADR-0013](adr/0013-notification-delivery.md))
**What is decided:** which channels exist in release 1, how delivery is made reliable, and how webhook risks are contained.

| Alternative | Verdict | Key trade-off |
|---|---|---|
| **In-app (always) + SMTP email + HMAC-signed webhook, delivered via outbox jobs in the incident's transaction** | **Recommended** | Free, standards-based, no vendor SDKs; incident and notification intent commit atomically; retry/dead-letter reuse D-3 machinery. Cost: production email needs an SMTP relay (Phase 9 choice, possibly paid); webhooks need an SSRF guard |
| Native Slack/Teams apps | Deferred | OAuth apps and more secrets; covered meanwhile by webhook relay |
| SMS / voice / push (Twilio, FCM/APNs) | Excluded | Paid; personal phone numbers |
| Send inline from the evaluator | Rejected | Provider slowness blocks evaluation; partial-failure risk |
| External notification service (Novu, Apprise sidecar) | Rejected | New infrastructure + trust boundary |

**Controls included:**
- SSRF guard: HTTPS only, private/metadata IP ranges blocked after DNS resolution with IP pinning, no redirects, 10 s timeout;
- signature with timestamp (replay window 5 min);
- secrets encrypted at rest with a rotatable key id;
- 6 attempts over ~32 min, then `dead`, visible on the incident;
- audited manual resend.

**Recommendation:** approve. **Follow-up decision (Phase 9):** production SMTP relay, which is a cost/approval item.

---

## D-14 — Authorization model ([ADR-0014](adr/0014-authorization-model.md))
**What is decided:** whether roles and permissions are fixed in code or configurable data.

| Alternative | Verdict | Key trade-off |
|---|---|---|
| **Fixed roles in code** (org_admin, engineer, operator, analyst + platform flag), named permissions on every route | **Recommended** | Smallest attack and test surface; every route × role can be tested exhaustively; no escalation through permission editing. Cost: customers cannot define custom roles |
| Role/permission tables, custom roles per org | Later, if required | Flexible, but role editing is itself a privilege-escalation surface; much larger UI and test scope |
| Policy engine (OPA/Cedar/Casbin) | Rejected | New dependency/sidecar; overkill for 4 roles |
| Per-resource ACLs (e.g. per site) | Not required | Adds an ACL join to every query; complicates RLS |

**Deviation you would be approving:** the SRS §6 entity "Role / Permission" is implemented as code, not tables. **Migration path:** permission names are already strings, so tables can be introduced later without touching routes or services (ADR-0014).

**Recommendation:** approve.

---

## D-15 — No Redis ([ADR-0015](adr/0015-no-redis.md))
**What is decided:** whether release 1 includes Redis (or a similar cache/broker).

| Use case | Without Redis (recommended) | Compromise accepted |
|---|---|---|
| Login brute-force throttling | Postgres table, written only on failures | none material |
| General API rate limit (600 req/min/user) | in-process token bucket per `api` instance | **approximate across instances** (N instances ≈ N × limit). It protects capacity, not security |
| Sessions | indexed Postgres lookup per request | one cheap DB read per request |
| Real-time fan-out | LISTEN/NOTIFY (D-9) | NOTIFY throughput limit, measured in Phase 8 |
| Job queue | outbox (D-3, approved) | — |
| Caching / locks | none needed / Postgres advisory locks | repeated identical dashboard queries hit the DB |

**Triggers that would justify a Redis ADR (UR-4):** measured evidence that sessions or rate limiting are a top-3 DB/latency contributor at target load, or that exact global rate limits/quotas become a requirement, or that NOTIFY fan-out hits its limit.

**Recommendation:** approve. This is the same principle you set in UR-4, applied to Redis specifically.

---

## D-12 — Retention and workloads: implications summary ([ADR-0009](adr/0009-retention-and-aggregation.md) §3–§6)
These are estimates from stated assumptions; nothing is measured yet.

| | W2 storage (steady state, + 25% headroom) | W1 storage |
|---|---|---|
| Original rev. 1 proposal | ≈ 660–750 GB | — |
| **Rev. 2 recommended: raw 30 d / 1-min 180 d / 1-h 2 y** | **≈ 155–290 GB** | ≈ 1.3–2.6 GB |
| Lean: 7 d / 90 d / 1 y | ≈ 91–130 GB | < 2 GB |
| Extended: 90 d / 1 y / 3 y | ≈ 310–680 GB | < 4 GB |

Findings:
1. The original proposal wasted most of its space on uncompressed data. Rev. 2 fixes this:
   - compress raw after 1 day;
   - compress the rollups;
   - drop the per-point `message_id` and the second index;
   - size chunks per workload.
2. **This development machine has 99 GB free.** W2 steady state cannot be demonstrated here under any option. W2 is therefore load-tested in bounded runs (2 h ≈ 3 GB). 30-day capacity is projected from *measured* bytes/point.
3. W2 generates an estimated 110–350 GB/day of WAL. That makes production backups physical + WAL archiving (Phase 9), not `pg_dump`.
4. Rollups can only be recomputed while raw data is retained, so rev. 2 stores `sum_sq` now (stddev later).
5. Lowering retention later is irreversible deletion, so it is treated as a destructive change needing approval.

**Recommendation:** approve rev. 2 as the configurable default, with the numbers made final after spike SP-3 measures bytes/point and WAL. Alternatively, choose the lean option if storage cost matters more than 30-day raw drill-down.

---

## Other items still Proposed (routine; resolved by blueprint approval unless you object)
- D-1 modular monolith;
- D-17/D-18 telemetry idempotency key and device-only topics (ADR-0012);
- D-19 toolchain (ADR-0011);
- D-23/D-24 documentation layout and ADR split;
- D-22: no further skills (optional: Timescale's official skills, now relevant since D-4 is approved).
