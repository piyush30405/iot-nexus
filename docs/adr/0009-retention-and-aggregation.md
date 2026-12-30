# ADR-0009 — Telemetry retention, compression, aggregation and workload profiles

- **Status:** **Accepted** (user, 2026-12-30, D-12 final): raw 30 d / 1-minute 180 d / 1-hour 2 y with design changes V-1…V-8, as configurable defaults. The provisional acceptance was converted to final after MX-1 (§8–§9, [measurements/MX-1.md](../measurements/MX-1.md)). C-12.7 (no full W2 load test locally) and C-12.8 (no retention reduction or permanent deletion without explicit user approval) remain in force. · **Date:** 2026-12-30 (rev. 4, final)

## Conditions (user, 2026-12-30)
| # | Condition | Where |
|---|---|---|
| C-12.1 | Conduct the bounded storage measurement experiment | §8 (MX-1) |
| C-12.2 | Measure actual bytes per telemetry point | MX-1 step 3 |
| C-12.3 | Validate compression and rollup storage | MX-1 steps 3–4 |
| C-12.4 | Recalculate W1 and W2 capacity projections | MX-1 step 6 → this ADR rev. 4 |
| C-12.5 | Validate backup and recovery requirements | MX-1 step 5 |
| C-12.6 | Document operational implications and limitations | §5 (updated with measured values) |
| C-12.7 | **No full W2 load testing on the user's local machine** (disk capacity) | §3.5, §8, TEST_STRATEGY §2 |
| C-12.8 | **Any destructive retention reduction or permanent data deletion requires explicit user approval** | §5 and the retention guard below |
| C-12.9 | Keep the measured storage figures and backup/restore evidence in this ADR (user, D-12 final acceptance) | §9 and [measurements/MX-1.md](../measurements/MX-1.md); superseding revisions must carry the evidence forward |
| C-12.10 | **Production capacity planning must account for backups, WAL, indexes and operational headroom**, not only table data (user, D-12 final acceptance) | Phase 9 sizing must include all of these (measured basis): database incl. indexes (MX-1 228.8 B/point hot, 9.58 B/point compressed; §9), WAL generation (608 B/point at load: ≈ 131 GB/day at W2 for points alone) and the WAL archive needed for PITR, backup copies (logical dump ≈ 6.4 B/point; physical base backups ≈ database size, times the retained copies), and ≥ 25 % operational headroom (compression temp space, vacuum, bloat, growth). A sizing table without these items does not satisfy D-12 |
- **Requirements:** FR-TEL-012, FR-AN-002/003/006, NFR-PERF-001/002, FR-OPS-006
- **Evidence status:** every number below is an **estimate** derived from stated assumptions. Nothing is measured yet. SP-3 and Phase 8 replace the assumptions with measured bytes/point and throughput (NFR-PERF-001).

## 1. Workload profiles (proposed)
| Profile | Devices | Rate | Metrics/msg | Series (devices × metrics) | Points/s | Points/day | Purpose |
|---|---|---|---|---|---|---|---|
| W1 demo | 25 (2–3 orgs) | 1 msg / 5 s | 4 | 100 | 20 | 1.73 M | local demo, E2E |
| W2 design target | 1,000 | 1 msg / 2 s | 5 | 5,000 | **2,500** (500 msg/s) | 216 M | throughput target |
| W3 burst | 1,000 | 5× W2 for 60 s | 5 | 5,000 | 12,500 | — | backpressure test |

Storage scales **linearly with points/s** for raw data and **with series count** for rollups. §3.4 gives per-unit figures, so other workloads can be computed directly.

## 2. Revised proposal (rev. 2)
The original defaults are unchanged. The analysis exposed six storage/IO problems, and these revisions fix them:

| # | Change from rev. 1 | Why (see §3–§5) |
|---|---|---|
| V-1 | Compress raw chunks after **1 day** (was 3) | uncompressed "hot" data dominates storage at W2 (≈ 3.5× less hot data) |
| V-2 | **Compress continuous aggregates** too (1-minute after 7 d, 1-hour after 30 d) | uncompressed 1-minute rollups at W2/180 d would be ~260 GB |
| V-3 | Drop per-point `message_id`; keep only the one unique index `(device_id, metric_id, event_time)` | −~25% raw row size and −1 index. Traceability is preserved: `msg_id` is logged and quarantined, and `(device, event_time)` identifies the message |
| V-4 | **Chunk interval set per workload** (`IOTN_TELEMETRY_CHUNK_INTERVAL`): default 1 day (W1); **1 hour** for W2 on this host | TimescaleDB guidance: recent chunks + indexes should fit in ~25% of DB memory |
| V-5 | Rollup columns `min, max, sum, count, sum_sq` (avg and stddev derived on read) | rollups **cannot be rebuilt once raw data is past retention**, so cheap statistics are kept now to keep options open |
| V-6 | Ingest writes `devices.last_seen_at` at most every 10 s per device; `rule_eval` jobs only when a device has applicable enabled rules | cuts hot-row update and outbox WAL at W2 (§4) |

Retention defaults (production defaults, configurable per deployment; per-tenant retention still deferred):

| Data | Retention | Compression |
|---|---|---|
| Raw points | **30 days** | after 1 day |
| 1-minute rollup | **180 days** | after 7 days |
| 1-hour rollup | **2 years** | after 30 days |
| Quarantine 7 d · succeeded outbox 24 h · notification attempts 90 d · audit 400 d (no auto-purge v1) · `incident_events` and `device_status_events` 400 d (they back the C-9.4 recovery feeds) · sessions/invites expiry + 7 d | unchanged | — |

**Late-arrival bound:** 7 days (unchanged). With compression after 1 day, late points land in **compressed** chunks. TimescaleDB supports inserts with `ON CONFLICT` there, at a higher per-row cost. This is acceptable because late data is rare. *Verify in SP-3 and T-TEL-006 with compressed chunks*; fallback: 48 h late bound.

**Query routing:**
- `bucket=auto` uses raw data for ranges ≤ 6 h, 1-minute data for ≤ 7 d, hourly otherwise.
- Hard limits:
  - ≤ 2,000 points per series;
  - range ≤ 90 d (raw/1-minute), ≤ 2 y (hourly);
  - summary ≤ 100 devices per request;
  - `statement_timeout` 30 s interactive, 5 min exports;
  - ≤ 2 concurrent exports per org and ≤ 4 per `api` instance.

## 3. Storage implications

### 3.1 Assumptions
| Item | Value | Basis |
|---|---|---|
| Raw row, uncompressed (V-3 layout: 3 UUIDs, 2 timestamps, float8, int2) | heap ≈ 108 B + unique index ≈ 58 B → **≈ 165 B/point** (range 150–200) | PG tuple header 24 B + 74 B data + alignment + 4 B line pointer; B-tree entry 40 B key + 8 B header + pointer, 90% fill |
| Raw, compressed | **8–20 B/point** | TimescaleDB columnstore (delta-of-delta timestamps, Gorilla-style floats, segmentby stored once per 1,000-row batch). Vendor-reported ratios of 90%+ apply to regular time series; noisy floats compress worse, hence the wide range. **Must be measured** |
| Rollup row, uncompressed | ≈ 200 B incl. index | 3 UUIDs + bucket + 5 stats + headers + index |
| Rollup row, compressed | 15–40 B | more value columns per row than raw |
| Hot window | ≈ 1.2 days uncompressed with V-1 | 1 day + current chunk |

### 3.2 W2 (2,500 points/s, 5,000 series): steady state by retention option
| | Raw | 1-minute rollup | 1-hour rollup | **Total** | + 25% headroom (WAL, temp during compression, bloat) |
|---|---|---|---|---|---|
| **Rev. 1 as originally proposed** (compress after 3 d, uncompressed caggs, extra index + message_id) | 204 hot (3.5 d × 270 B: extra index + message_id) + 46–114 = ≈ 250–320 GB | ≈ 260 GB | ≈ 17 GB | **≈ 530–600 GB** | ≈ 660–750 GB |
| **A. Rev. 2 (recommended defaults): 30 d / 180 d / 2 y** | 43 hot + 50–124 compressed = **93–167 GB** | 10 + 19–50 = **29–60 GB** | **2–4 GB** | **≈ 124–231 GB** | ≈ 155–290 GB |
| B. Lean: 7 d / 90 d / 1 y | 43 + 10–25 = 53–68 GB | 10 + 9–24 = 19–34 GB | 1–2 GB | ≈ 73–104 GB | ≈ 91–130 GB |
| C. Extended: 90 d / 1 y / 3 y | 43 + 153–384 = 196–427 GB | 10 + 39–103 = 49–113 GB | 3–6 GB | ≈ 248–546 GB | ≈ 310–680 GB |

### 3.3 W1 (20 points/s, 100 series)
Option A ≈ **1.3–2.6 GB** total (raw 0.7–1.3 GB, 1-minute 0.6–1.2 GB, 1-hour < 0.1 GB). Options B and C differ by under ±2 GB. Storage is not a constraint for the demo.

### 3.4 Per-unit figures (for other workloads)
- Raw: hot ≈ **17 GB per 1,000 points/s** (1.2 d), plus **0.7–1.7 GB per day of retention per 1,000 points/s** compressed.
- 1-minute rollup: per **1,000 series** ≈ 2 GB uncompressed for the first 7 d, then **22–58 MB per retained day**.
- 1-hour rollup: per 1,000 series ≈ **0.15–0.35 GB per year** compressed, plus ≈ 0.15 GB for the uncompressed first 30 d.

### 3.5 What this means on the current development host (measured 2026-12-30)
- **C: has 99 GB free** (452 GB disk, 79% used), and Docker Desktop's data lives on it.
- W1 under any option: fine.
- **W2 steady state does not fit on this machine under any option** (even option B needs ≈ 91–130 GB with headroom).
- Consequence (C-12.7): **no full W2 load test runs on this machine.**
  - Locally, only the bounded storage measurement MX-1 (§8) and a *scaled* ingest test are allowed: at most 15 min and at most 5 GB of data, with an automatic disk guard (T-OPS-008).
  - Full-rate sustained W2/W3 tests run only in a separately approved environment (Phase 8/9 approval item; may have a cost).
- 30-day capacity for production is **projected** from measured bytes/point × the approved retention, never "demonstrated" on the laptop. Every report must state this explicitly.

## 4. Performance implications
| Area | Implication at W2 | Mitigation / bound |
|---|---|---|
| Ingest write rate | 2,500 point inserts/s + 2,500 latest-value upserts/s + ≤ 500 outbox jobs/s, batched ~1 transaction per 500 messages | batching (ADR-0003); latest-value upserts are HOT updates (no indexed column changes); V-6 reduces `last_seen` and outbox writes |
| WAL volume (estimate) | base ≈ 1.3 MB/s; 2–4 MB/s with full-page writes after checkpoints → **≈ 110–350 GB/day of WAL generated** (recycled locally; it matters for replication and PITR archiving) | V-3/V-6 cut it materially; `checkpoint_timeout`/`max_wal_size` tuning; WAL compression; measure in Phase 8 |
| Memory / chunk sizing | at W2 one hour of raw ≈ 1.5 GB (heap + index). With ~4–6 GB for Postgres in Docker, **1-hour chunks** keep the active chunk within ~25% of DB memory; 1-day chunks would not (≈ 36 GB/day) | V-4; production on a larger server can use 6–12 h chunks |
| Chunk count | W2 at 1 h × 30 d = 720 raw chunks | well within planner capability with time-based chunk exclusion; monitored |
| Series queries | ≤ 6 h raw at 0.5 Hz = 10,800 rows per series → one index range scan, bucketed to ≤ 2,000 points on read; 7 d via 1-minute = 10,080 rows; 90 d via hourly = 2,160 rows | expected tens of ms (target p95 ≤ 300 ms, PRD §5); verified with EXPLAIN in Phase 7/8 |
| Summaries | 100 devices × 90 d hourly ≈ 216 k rows | device cap per request; statement timeout |
| Exports | ≤ 1 M rows streamed; holds one connection and snapshot for seconds to a minute | concurrency caps; separate timeout; streaming writer (no buffering in memory) |
| Late inserts into compressed chunks | costs more per row (segment decompress + recompress) | rare by definition; counted; fallback 48 h bound |
| Background jobs | compression of ~216 M rows/day (1-hour chunks → ~24 small jobs/day); 1-minute rollup refresh every minute over invalidated ranges only (~150 k new points/min → ~5 k rollup rows) | TimescaleDB job scheduler; job error metrics; CPU measured in Phase 8 |

## 5. Operational implications
| Topic | Implication | Proposal |
|---|---|---|
| Disk monitoring | storage grows until retention is reached, then plateaus | disk alerts at 70% / 85%; dashboard of `hypertable_detailed_size` and `hypertable_compression_stats` (measured ratio vs the 8–20 B assumption) |
| Retention enforcement | `drop_chunks` removes whole chunks: instant, no vacuum bloat | job-failure alerts from `timescaledb_information.job_errors` |
| Changing retention later | lowering applies at the next policy run and **is irreversible data deletion**; raising only affects data not yet dropped | **C-12.8:** any reduction needs explicit user approval. Enforced by the retention guard: the migration/CLI that changes a policy refuses a shorter interval unless `--approved-by-user <decision-id>` is given, and records an audit event (T-OPS-009) |
| Changing rollups later | new aggregates can only be computed back as far as raw retention (30 d) | V-5 (store `sum_sq` now); any cagg redefinition = migration with backfill plan |
| Backups (production, Phase 9) | at ~150–290 GB, logical `pg_dump` and restore take hours (RTO hours); WAL archiving volume ≈ 110–350 GB/day before compression | physical backups + WAL archiving (pgBackRest or WAL-G; both open source) and RPO/RTO to be set in Phase 9; local W1 keeps `pg_dump` |
| Per-tenant retention | impossible with shared chunks without expensive `DELETE`s | stays deferred; would need a new ADR |
| Upgrades | extension update is fast; PG major via `pg_upgrade --link` | rehearsed per ADR-0004 C-4.5 |
| Cost signal (production, not a quote) | option A at W2 needs on the order of 200–300 GB of fast SSD plus backup/WAL storage; option B about half | costed in Phase 9 with a real provider price list (approval item) |

## 6. Recommendation (unchanged by the user's provisional approval)
1. Use option A (rev. 2) and V-1…V-6 as the candidate defaults; all values stay configurable per deployment.
2. Keep W1/W2/W3 as profiles. W2/W3 full-rate tests run only in an approved non-local environment (C-12.7).
3. Make the numbers final only after MX-1 (§8). If measured compressed size exceeds 20 B/point, or the WAL rate extrapolated to W2 exceeds 4 MB/s, revise this ADR before Phase 7.

## 7. Alternatives considered
| Alternative | Why not recommended |
|---|---|
| Keep rev. 1 unchanged | ≈ 530–600 GB at W2, mostly avoidable uncompressed data |
| Option B (lean) | half the storage, but only 7 days of raw drill-down and 90 days of minute-level history; a product choice, offered if you prefer cost |
| Option C (extended) | 2–3× option A; no stated requirement for 90-day raw history |
| Downsample at ingest (store only 1-minute averages) | destroys raw data needed for alert forensics and exports |
| Wide rows (one row per message, JSONB metrics) | fewer rows but poor compression and indexing per metric; complicates per-metric rules and aggregates |

## 8. MX-1 — bounded storage measurement experiment (C-12.1–C-12.5)
- **When:** Phase 1, immediately after the TimescaleDB image is pinned (ADR-0004 C-4.1). It needs Phase 1 authorisation.
- **Where:** this machine, in a **separate scratch Compose project** with its own volume. It never touches the dev database.

1. **Guardrails.** Abort before starting if C: has < 50 GB free. Abort during the run if the scratch DB exceeds 8 GB or free disk drops below 40 GB (T-OPS-008).
2. **Data.** Bulk-load (`COPY`, not via MQTT, because this is a storage test, not a load test) 2 hours of W2-shaped data: 1,000 devices × 5 metrics × 0.5 Hz ≈ 18 M points (≈ 3 GB uncompressed estimated). Signal shapes come from the simulator profiles (sinusoid + noise, random walk, step changes, constant, boolean), so compression reflects realistic, not ideal, data. A second, W1-shaped set covers the low-rate case.
3. **Raw measurement.** Using the rev. 2 schema, measure via `hypertable_detailed_size`:
   - heap + index bytes/point uncompressed;
   - compression and `hypertable_compression_stats`: bytes/point compressed, per signal shape;
   - compression job duration.
4. **Rollups.** Build `telemetry_1m`/`telemetry_1h` (V-5 columns), compress them, and measure bytes/row both ways and refresh duration.
5. **Backup/recovery (C-12.5).** Time and size `pg_dump -Fc` of the scratch DB, restore it with the TimescaleDB pre/post-restore procedure into an empty instance, and verify row counts and checksums. Extrapolate dump/restore time to the W2 projections, and record whether logical backup meets a candidate RTO. If it does not, physical backup + WAL archiving becomes a Phase 9 requirement. WAL rate is sampled during the load (`pg_stat_wal`) as an input to the archive volume estimate.
6. **Recalculate (C-12.4).** Replace the §3 assumptions with measured values, recompute the W1 and W2 tables for options A/B/C, and update §4–§5 (C-12.6). The result is published as this ADR's rev. 4, with the raw measurements in `docs/measurements/MX-1.md` (command log, versions, hardware).
7. **Cleanup.** Destroy the scratch Compose project and its volume. This is the experiment's own synthetic data, created by the experiment, so it is **not** covered by C-12.8. This interpretation is stated for the user's confirmation in the Phase 0 approval summary.

**Exit:** the user reviews rev. 4 and gives final acceptance of D-12 (or chooses B/C/other values).

## 9. Rev. 4: MX-1 measured results (2026-12-30)
Full report: [measurements/MX-1.md](../measurements/MX-1.md). Conditions C-12.1–C-12.6 are addressed there. C-12.7 held: no W2 load test, and the disk guard was active throughout.

| Assumption (§3.1) | Measured |
|---|---|
| raw uncompressed 150–200 B/point | **228.8** (index 119.5: default time index + B-tree page splits) |
| raw compressed 8–20 B/point | **9.58** (ratio 23.9×); noisy analogue signals ≈ 14.8 |
| 1-minute rollup 200 B/row uncompressed, 15–40 B/row compressed | **233.5 / 30.5** (steady-state segments, MX-1b) |
| WAL | 608 B/point during bulk load, i.e. 1.52 MB/s at W2 for points alone |
| backup/restore | logical dump + restore **verified** (counts and checksums identical); W2 option A ≈ 41 GB dump, ~46 min dump / ~22 min restore (linear, optimistic) |

**Recalculated W2 storage (+25 % headroom):**
- **A (30 d / 180 d / 2 y): ≈ 215–261 GB**;
- B (7 d / 90 d / 1 y): ≈ 129–140 GB;
- C (90 d / 1 y / 3 y): ≈ 423–555 GB.

W1 option A ≈ 3 GB.

**Design changes adopted from the measurement (rev. 4):**
- V-7: create telemetry hypertables with `create_default_indexes => false`, so the unique index is the only one (ADR-0012). The expected index saving must be measured in Phase 4 before it is claimed.
- V-8: production backups at W2 need physical backup + WAL archiving if RPO < 24 h. Logical dumps remain valid for local and small deployments.

**Recommendation for the final D-12 decision:** accept option A (30 d / 180 d / 2 y) with V-1…V-8 as the configurable defaults. Production sizing, as an order of magnitude at W2: ~260 GB of database storage plus WAL archive and backup space, costed in Phase 9. Option B halves storage if 7-day raw drill-down is acceptable.
