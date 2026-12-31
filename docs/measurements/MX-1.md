# MX-1 — Bounded storage measurement (D-12 evidence)

- **Run:** 2026-12-30. MX-1 at 17:31 UTC, MX-1b at 17:33 UTC. Tool: `backend/tools/mx1_storage.py` (re-runnable). Raw results: [MX-1-results.json](MX-1-results.json), [MX-1b-results.json](MX-1b-results.json).
- **Conditions honoured:**
  - C-12.7 / I-2: no ingest load test, and no full W2 workload. Data was bulk-loaded with SQL.
  - The disk guard was active throughout: 50 GiB start floor (free at start: 92.5 GiB), mandatory 40 GiB floor, 5 GiB data cap (scratch DB peaked at 0.27 GB), 15-minute cap.
  - Scratch container and volume were destroyed after each run (`scratch_destroyed: true`, I-1). The dev database was never touched.
- **Environment:**
  - Windows 11 host with Docker Desktop (22 CPUs, 15.3 GiB RAM visible to Docker);
  - image `timescale/timescaledb:2.32.2-pg18@sha256:6b38…` (PostgreSQL 18.7, TimescaleDB 2.32.2);
  - `shared_buffers` 1 GB, `max_wal_size` 1 GB (timescaledb-tune at 4 GB / 4 CPUs);
  - telemetry off.

## 1. Dataset
- **MX-1:** 1,000 devices × 5 metrics × 3,600 samples, one every 2 s (2 h of W2-shaped data) = **18,000,000 points** in three 1-hour chunks. Rev. 2 narrow schema with the unique index `(device_id, metric_id, event_time)`.
- **Signal shapes:**
  - sine + noise and multi-frequency + noise, at 0.01 resolution;
  - steps, constant, boolean;
  - timestamps jittered ±50 ms;
  - `ingested_at` = event time + 20–500 ms.
- **Per-shape sample:** 6 hypertables of 720,000 points each.
- **MX-1b:** 100 series × 7 days of 1-minute rollup rows (1,008,000 rows) in 10-hour chunks, i.e. 600 rows per series per chunk. This is the steady-state segment size of the real 1-minute continuous aggregate. MX-1's 2-hour sample had only 120 rows per series.

## 2. Results
| Measure | ADR-0009 assumption | Measured | Assessment |
|---|---|---|---|
| Raw heap, uncompressed | ~108 B/point | **109.3** | matches |
| Raw indexes, uncompressed | ~58 B/point | **119.5** | **2× worse.** `create_hypertable` adds a default `event_time` index on top of the unique index, and inserts keyed by random UUIDs split B-tree pages |
| Raw total, uncompressed | 150–200 B/point | **228.8** | above range |
| Raw compressed (mixed shapes) | 8–20 B/point | **9.58** (ratio **23.9×**) | inside range, near the low end |
| Per shape, compressed | — | steps / constant / boolean **7.13**; sine / multi-frequency / random walk **14.78** | Inference: the two jittered timestamps cost ~7 B/point, and a noisy analogue value adds ~7.6 B/point. Identical values within each group come from page-granular sizing (8 KiB pages) on small tables |
| Compression preserved data | — | count and `sum(value)` identical before and after | ✅ |
| WAL during load | 1.3–4 MB/s at W2 (all writes) | **608 B/point**, i.e. **1.52 MB/s at W2 for telemetry points alone** (~131 GB/day) | Bulk-load figure; streaming ingest also writes latest-value and outbox rows, so expect a higher total |
| 1-minute rollup, uncompressed | ~200 B/row | **233.5** | slightly above |
| 1-minute rollup, compressed | 15–40 B/row | MX-1: 65.2 (small-sample artifact); **MX-1b steady state: 30.5** | inside range (MX-1b used) |
| 1-hour rollup, compressed | — | 80.4 B/row on 2 rows per series (not representative) | bounded 30.5–80.4 in projections; negligible in totals |
| Load / compress / refresh times | — | load 109.5 s (18 M rows), compress 25.4 s, 1-minute refresh 10.5 s, 1-hour refresh 0.7 s | single run, informational only |

## 3. Backup and restore validation (C-12.5)
- `pg_dump -Fc` of the compressed database (MX-1 data, rollups and shape tables, ≈ 22.3 M points): **142.6 MB in 9.6 s**.
- Restored into an empty database with `timescaledb_pre_restore()` → `pg_restore` → `timescaledb_post_restore()` in **4.7 s**.
- **Verified identical:** 18,000,000 points, `sum(value)` = 1,396,641,794.91, 601,305 one-minute rows, 11,305 one-hour rows.
- **Linear extrapolation to W2, raw data only** (optimistic, because hot uncompressed data dumps slower and needs index rebuilds on restore):

| Option | Dump size | Dump time | Restore time |
|---|---|---|---|
| A | ~41 GB | ~46 min | ~22 min |
| B | ~10 GB | ~11 min | ~5 min |
| C | ~124 GB | ~2.3 h | ~1.1 h |

- **Conclusion:** the logical backup/restore procedure works and is verified. At W2 under option A, a daily logical backup is feasible, but RPO would be 24 h and RTO about 0.5–1 h+. Any production RPO below a day needs physical backup + WAL archiving (pgBackRest/WAL-G), at about 131+ GB/day of WAL before compression. That is a Phase 9 requirement.

## 4. Recalculated capacity projections (C-12.4)
Formulas as in ADR-0009 §3, with the measured values above:
- 1.2-day uncompressed hot window;
- raw compressed 9.58 B/point (14.78 as the analogue-heavy upper bound);
- 1-minute rollups 233.5 B/row uncompressed for 7 days, then 30.5 B/row;
- 1-hour rollups 233.3 B/row for 30 days, then 30.5–80.4 B/row.

| Workload | Option | Raw | 1-minute | 1-hour | **Total** | **+25 % headroom** | Rev. 2 estimate (+25 %) |
|---|---|---|---|---|---|---|---|
| W1 | A 30 d / 180 d / 2 y | 1.0–1.2 GB | 1.0 | 0.1–0.2 | 2.0–2.4 GB | **≈ 3 GB** | 1.3–2.6 GB (total) |
| W1 | B 7 d / 90 d / 1 y | 0.6 | 0.6 | ≤ 0.1 | 1.2–1.3 GB | ≈ 2 GB | < 2 GB |
| W1 | C 90 d / 1 y / 3 y | 1.9–2.7 | 1.8 | 0.1–0.2 | 3.8–4.8 GB | ≈ 5–6 GB | < 4 GB |
| W2 | **A 30 d / 180 d / 2 y** | 118.9–151.2 GB | 49.8 | 3.4–7.6 | 172–209 GB | **≈ 215–261 GB** | 155–290 GB |
| W2 | B 7 d / 90 d / 1 y | 71.3–77.8 | 30.0 | 2.1–4.1 | 103–112 GB | ≈ 129–140 GB | 91–130 GB |
| W2 | C 90 d / 1 y / 3 y | 243–343 | 90.4 | 4.7–11.1 | 338–444 GB | ≈ 423–555 GB | 310–680 GB |

Per-unit figures for other workloads:
- **Raw:** ≈ 23.7 GB hot per 1,000 points/s, plus **0.83–1.28 GB per retained day** per 1,000 points/s.
- **1-minute rollup:** ≈ 2.4 GB uncompressed for the first week per 1,000 series, then **44 MB per retained day** per 1,000 series.

**What changed versus the estimates:**
- The **hot window is 37 % larger** (59 GB at W2 instead of 43) because of the indexes.
- **Compressed raw data is at the favourable end.**
- **Rollups are as estimated** once measured at a realistic segment size.

**Net result:** option A at W2 lands in the upper half of the earlier range, about 215–261 GB. This machine (≈ 93 GB free) still cannot hold W2 steady state under any option, as ADR-0009 §3.5 already stated.

## 5. Operational implications and limitations (C-12.6)
1. **Index overhead is the largest correctable cost.** Creating the hypertable with `create_default_indexes => false` relies on the unique index for time-range queries per series (ADR-0012), which should cut the 119.5 B/point index cost substantially. **Not measured yet:** measure in Phase 4 when the real migration is written, before claiming the saving.
2. **Synthetic data.** Real device signals may compress better or worse. Noisy analogue sensors approach 14.8 B/point, which the upper bounds above cover. Re-measure with simulator profiles in Phase 4 and with real data when available.
3. **Single runs.** No variance is reported. Timings depend on this laptop and are informational, not performance claims (NFR-PERF-001).
4. **WAL** was measured for bulk load only. Streaming-ingest WAL (with latest-value updates and outbox rows) is to be measured in SP-3 under the 15 min / 5 GB local limits.
5. **Late inserts into compressed chunks** (ADR-0009 §2) were not exercised here. That is covered by T-TEL-006 in Phase 4.
6. **Backup extrapolation is linear** and covers compressed data only. Production RPO/RTO is a Phase 9 decision.
