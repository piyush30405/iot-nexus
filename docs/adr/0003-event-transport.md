# ADR-0003 — Event transport: PostgreSQL transactional outbox (no Kafka/Redpanda in v1)

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-3) · **Approval: required** (materially different from the candidate architecture) · **Date:** 2026-12-30

## Conditions of acceptance (user, 2026-12-30)
| # | Condition | Where it is met | Verification |
|---|---|---|---|
| C-3.1 | Idempotency | idempotent handlers keyed by outbox id + domain keys (below); telemetry idempotency per ADR-0012 | T-OUT-001, T-TEL-005 |
| C-3.2 | Retry handling | bounded exponential backoff with jitter, `max_attempts`, lease expiry recovery | T-OUT-002 |
| C-3.3 | Dead-letter processing | `status='dead'` + `last_error_code`; platform API to list and requeue (audited); dead jobs never auto-deleted | T-OUT-003 |
| C-3.4 | Backlog monitoring | `iotn_outbox_pending`, `iotn_outbox_oldest_pending_seconds`, `iotn_outbox_dead_total`; alert thresholds below; `/platform/health` summary | T-OUT-004 |
| C-3.5 | Load testing | SP-3 early signal; T-NFR-PERF-001/002/004 in Phase 8 with W2/W3 (ADR-0009) | Phase 8 report |
| C-3.6 | Documented migration path if throughput is exceeded | §"Migration path" below | review |
| UR-4 | No Kafka/Redis/other infrastructure without a demonstrated requirement | the trigger metrics in §"Migration path" must be shown to be breached first | DECISION_LOG |

Backlog alert thresholds (initial, tuned in Phase 8): warn when `oldest_pending_seconds > 30` for 5 min; critical when `> 300` or `dead_total` increases.
- **Requirements:** FR-TEL-005/006/007/011, FR-ALT-007/008, NFR-REL-001/002, SRS §9 open decision 2

## Context
The candidate architecture listed Redpanda/Kafka, or a simpler durable worker/queue. What we need between "message received" and "derived work done":
- durability across restarts;
- idempotency;
- bounded retry with a dead state;
- backpressure;
- tenant context carried with each job.

Workload assumption to be approved (ADR-0009): design target W2 = 500 msg/s sustained.

## Options
| Option | Durability | Ops cost (local + prod) | Transactional with telemetry write? |
|---|---|---|---|
| A. Kafka / Redpanda between ingest and workers | High, replayable log | +1 stateful cluster (Redpanda ≥ 1–2 GB RAM), topic/partition/consumer-group ops, its own backup/monitoring | **No**: needs an outbox anyway to avoid dual-write loss |
| B. Redis Streams | Medium (AOF settings) | +1 stateful service | No (dual write) |
| C. NATS JetStream | High | +1 stateful service | No (dual write) |
| D. **PostgreSQL outbox table + `FOR UPDATE SKIP LOCKED` workers**; the MQTT broker's persistent session is the inbound buffer | High (same WAL as data) | **Zero new services** | **Yes**: telemetry, derived state and jobs commit atomically |

## Decision (proposed)
Option D.

Inbound path:
1. The broker holds QoS 1 messages for the `ingest` persistent session (clean start = false, session expiry 24 h, `max_queued_messages` bounded).
2. `ingest` uses **manual acknowledgement**. It PUBACKs only after the DB transaction commits. MQTT 5 *Receive Maximum* limits unacknowledged in-flight messages, so a slow or failed DB causes broker-side buffering, not consumer memory growth (FR-TEL-011).
3. The consumer batches up to 500 messages or 200 ms per transaction:
   - insert points with `ON CONFLICT DO NOTHING`;
   - upsert `device_latest` only where the event is newer;
   - insert an `outbox` row per *newly inserted* message for rule evaluation;
   - `NOTIFY` for live updates (ADR-0007).

   It then commits and acks.
4. Invalid messages: written to `quarantined_messages` with a reason code, then acked (poison messages must not block the queue).

Outbox semantics:
- `outbox(id uuidv7, organization_id, kind, payload jsonb, status, attempts, max_attempts, next_attempt_at, locked_until, last_error_code, created_at)`.
- Workers claim through the `SECURITY DEFINER` function `iotn_claim_jobs(kind, n)`. The outbox holds every tenant's rows under RLS (ADR-0005, DATA_MODEL §3.5). The function wraps `SELECT … WHERE status='pending' AND next_attempt_at <= now() ORDER BY id FOR UPDATE SKIP LOCKED LIMIT n`, sets `status='running'` and `locked_until`, and returns the jobs. Each job then runs in its own transaction with `app.org_id = job.organization_id`. Expired leases become claimable again (crash recovery).
- Handlers are **idempotent**, keyed by outbox id plus domain keys (e.g. one open incident per rule × device).
- Failure → `attempts += 1`, exponential backoff with jitter (base 2 s, cap 5 min). After `max_attempts` (default 8) → `status='dead'`, visible in metrics and ops API. A manual requeue is an audited admin action.
- Delivery semantics: **at-least-once** delivery, **effectively-once** effects through idempotent handlers.
- Ordering: no global order. Per-device ordering is not guaranteed across workers; handlers use event time and per-key state with optimistic version checks (see ADR-0008).

## Rationale
Kafka only pays off at throughput, fan-out or replay levels we have not measured. It would still need an outbox to be correct. A Postgres outbox gives atomicity for free, and its throughput comfortably exceeds W2 on modest hardware. Phase 8 measures it; we do not assume it.

## Consequences
- The DB is the throughput bottleneck for both telemetry and jobs → monitored (outbox depth, oldest pending age).
- Outbox rows are deleted after success (a housekeeping job keeps 24 h for debugging) to avoid bloat; autovacuum tuning on that table.
- No replay of raw telemetry from a log. Reprocessing is done from stored telemetry.

## Risks
- `NOTIFY` inside high-rate transactions serialises commits on a global lock → mitigated by one `NOTIFY` per batch with coalesced payload; measured in Phase 8.
- If measured load exceeds Postgres capacity, ingest→worker moves to a log (Kafka/Redpanda/NATS) behind the same handler interface.

## Migration path (condition C-3.6)
**Triggers.** All of them are measured, never assumed. Any one of these, sustained after tuning (batch size, indexes, autovacuum, worker count), starts the migration:
1. sustained ingest target cannot be met at ≤ 70% DB CPU, or WAL/IO saturation;
2. outbox `oldest_pending_seconds` exceeds 300 s at target load with workers scaled out;
3. NOTIFY commit serialisation measurably limits ingest transaction rate;
4. a new requirement for raw-event replay, or for several independent consumers of the event stream.

**Design properties that keep the migration cheap (built from Phase 4):**
- Handlers implement `JobHandler.handle(job: Job) -> None` and never read the outbox table directly. The transport is the `JobSource` port.
- Job payloads are versioned JSON (`{"v":1,…}`) carrying `organization_id`, `request_id` and domain keys, so they can be published unchanged as log messages.
- Idempotency lives in the handlers, so at-least-once from any log is safe.

**Steps:**
1. Write an ADR for the chosen log (Redpanda/Kafka/NATS JetStream) with measured evidence; get user approval (new infrastructure).
2. Add an **outbox relay**: it reads committed outbox rows in id order, publishes them to the log (key = `organization_id:device_id` for per-device ordering), then marks them `relayed`. This is the transactional-outbox pattern, so there is still no dual-write from ingest.
3. Run log consumers in shadow mode, using the same handlers with side effects disabled. Compare results and lag.
4. Cut over one job kind at a time (rule_eval first, then notify). Roll back by switching that kind's `JobSource` back.
5. Optionally, move ingest's telemetry writes behind the log only if trigger 1 is DB-write bound. That is a separate ADR, because it changes the atomicity guarantees.

## Revisit when
Any migration trigger above is met.
