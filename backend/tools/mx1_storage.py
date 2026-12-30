"""MX-1: bounded storage measurement for D-12 (ADR-0009 §8, conditions C-12.1-C-12.7, interpretation I-2).

Runs only against a throwaway PostgreSQL+TimescaleDB container with its own volume; never touches the dev
database. The disk guard enforces the 50 GiB start floor, the mandatory 40 GiB floor, a 5 GiB data cap and a
15-minute cap. Data is bulk-loaded with SQL (a storage measurement, not an ingest load test: no full W2 run).
The scratch container and volume are destroyed at the end (synthetic data created by this run, I-1).

Usage (from backend/):  uv run python tools/mx1_storage.py
"""

import json
import platform
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from iotnexus.ops.disk_guard import GIB, DiskGuard

REPO = Path(__file__).resolve().parents[2]
NAME, VOLUME, PORT = "iotn-mx1-pg", "iotn-mx1-pgdata", 15499
DEVICES, METRICS, SAMPLES, STEP_S = 1000, 5, 3600, 2  # 2 h of W2-shaped data: 18 M points
SHAPE_DEVICES = 200  # per-shape sample: 200 series x 3600 samples
BATCHES = 10

VALUE = {  # 0.01 sensor resolution for analogue signals (quantisation matters for compression)
    0: "round((20 + 5*sin(2*pi()*i/1800.0 + dv.n) + (random()-0.5)*0.2)::numeric, 2)::float8",
    1: "round((100 + 3*sin(i/97.0 + dv.n) + 2*sin(i/13.0) + (random()-0.5))::numeric, 2)::float8",
    2: "(mod(floor((i + dv.n*37)/600.0)::int, 4) * 25.0)",
    3: "230.0",
    4: "CASE WHEN mod((i + dv.n)/300, 2) = 0 THEN 1.0 ELSE 0.0 END",
}
SHAPES = {
    "sine_noise": VALUE[0],
    "multi_freq_noise": VALUE[1],
    "steps": VALUE[2],
    "constant": VALUE[3],
    "boolean": VALUE[4],
    "random_walk": "round((50 + sum(random()-0.5) OVER (PARTITION BY dv.n ORDER BY i))::numeric, 2)::float8",
}

SCHEMA = """
CREATE TABLE {t} (
  organization_id uuid NOT NULL, device_id uuid NOT NULL, metric_id uuid NOT NULL,
  event_time timestamptz NOT NULL, value double precision NOT NULL, ingested_at timestamptz NOT NULL,
  schema_version smallint NOT NULL DEFAULT 1,
  UNIQUE (device_id, metric_id, event_time));
SELECT create_hypertable('{t}', by_range('event_time', INTERVAL '1 hour'));
ALTER TABLE {t} SET (timescaledb.compress, timescaledb.compress_segmentby = 'organization_id, device_id, metric_id',
                     timescaledb.compress_orderby = 'event_time DESC');
"""
ROWS_FROM = """
FROM devices dv JOIN dm ON dm.device_id = dv.device_id
CROSS JOIN LATERAL generate_series(0, {samples} - 1) i
CROSS JOIN LATERAL (SELECT TIMESTAMPTZ '2026-12-01 00:00:00+00' + make_interval(secs => i*{step} + mod(dv.n, {step})
                    + (random()*0.1 - 0.05)) AS t) ts
"""


class DockerError(RuntimeError):
    pass


def docker(*args: str) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607
    if result.returncode != 0:
        # Never echo the arguments: they can contain the scratch password (PGPASSWORD=...).
        raise DockerError(
            f"docker {args[0]} failed (exit {result.returncode}): {result.stderr.strip()[:500]}"
        )
    return result.stdout.strip()


def lock_value(key: str) -> str:
    for line in (REPO / "infra" / "versions.lock").read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1]
    raise KeyError(key)


def one(cur: psycopg.Cursor[Any], sql: str, params: tuple[Any, ...] = ()) -> Any:
    row = cur.execute(sql, params).fetchone()
    assert row is not None
    return row[0]


def size(cur: psycopg.Cursor[Any], relation: str) -> int:
    return int(one(cur, "SELECT total_bytes FROM hypertable_detailed_size(%s)", (relation,)) or 0)


def db_size(cur: psycopg.Cursor[Any]) -> int:
    return int(one(cur, "SELECT pg_database_size(current_database())"))


def timed(timings: dict[str, float], key: str, fn: Any) -> None:
    started = time.perf_counter()
    fn()
    timings[key] = round(time.perf_counter() - started, 2)


def measure(cur: psycopg.Cursor[Any], guard: DiskGuard) -> dict[str, Any]:
    r: dict[str, Any] = {"timings_s": {}}
    t = r["timings_s"]
    cur.execute(
        "CREATE TABLE devices AS SELECT d AS n, gen_random_uuid() AS device_id, "
        "(ARRAY[gen_random_uuid(), gen_random_uuid(), gen_random_uuid()])[1 + mod(d, 3)] AS organization_id "
        "FROM generate_series(0, %s - 1) d",
        (DEVICES,),
    )
    cur.execute(
        "CREATE TABLE dm AS SELECT dv.device_id, k, gen_random_uuid() AS metric_id "
        "FROM devices dv CROSS JOIN generate_series(0, %s - 1) k",
        (METRICS,),
    )
    cur.execute(SCHEMA.format(t="telemetry_points"))

    # Main W2-shaped dataset, loaded in batches so the guard can stop the run between them.
    value_case = "CASE dm.k " + " ".join(f"WHEN {k} THEN {v}" for k, v in VALUE.items()) + " END"
    wal_start = one(cur, "SELECT pg_current_wal_lsn()")
    load_started = time.perf_counter()
    per = DEVICES // BATCHES
    for b in range(BATCHES):
        cur.execute(
            "INSERT INTO telemetry_points (organization_id, device_id, metric_id, event_time, value, ingested_at) "
            f"SELECT dv.organization_id, dv.device_id, dm.metric_id, ts.t, {value_case}, "
            "ts.t + make_interval(secs => 0.02 + random()*0.48) "
            + ROWS_FROM.format(samples=SAMPLES, step=STEP_S)
            + " WHERE dv.n >= %s AND dv.n < %s",
            (b * per, (b + 1) * per),
        )
        guard.check(db_size(cur))
    t["load_main"] = round(time.perf_counter() - load_started, 2)
    rows = int(one(cur, "SELECT count(*) FROM telemetry_points"))
    wal = float(one(cur, "SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), %s)", (wal_start,)))
    r["wal_bytes_per_point_load"] = round(wal / rows, 1)
    cur.execute("VACUUM ANALYZE telemetry_points")
    det = cur.execute(
        "SELECT table_bytes, index_bytes, toast_bytes, total_bytes FROM hypertable_detailed_size('telemetry_points')"
    ).fetchone()
    assert det is not None
    r["main"] = {
        "points": rows,
        "chunks": one(cur, "SELECT count(*) FROM show_chunks('telemetry_points')"),
        "uncompressed_heap_bytes_per_point": round(det[0] / rows, 1),
        "uncompressed_index_bytes_per_point": round(det[1] / rows, 1),
        "uncompressed_total_bytes_per_point": round(det[3] / rows, 1),
    }
    checksum = cur.execute("SELECT count(*), round(sum(value)::numeric, 2) FROM telemetry_points").fetchone()
    timed(
        t,
        "compress_main",
        lambda: cur.execute("SELECT count(compress_chunk(c)) FROM show_chunks('telemetry_points') c"),
    )
    guard.check(db_size(cur))
    compressed = size(cur, "telemetry_points")
    r["main"]["compressed_total_bytes_per_point"] = round(compressed / rows, 2)
    r["main"]["compression_ratio"] = round(det[3] / compressed, 1)
    after = cur.execute("SELECT count(*), round(sum(value)::numeric, 2) FROM telemetry_points").fetchone()
    r["main"]["checksum_unchanged_by_compression"] = checksum == after

    # Rollups with the V-5 columns, measured uncompressed and compressed.
    cur.execute(
        "CREATE MATERIALIZED VIEW telemetry_1m WITH (timescaledb.continuous) AS "
        "SELECT time_bucket(INTERVAL '1 minute', event_time) AS bucket, organization_id, device_id, metric_id, "
        "min(value) AS min, max(value) AS max, sum(value) AS sum, count(*) AS count, sum(value*value) AS sum_sq "
        "FROM telemetry_points GROUP BY 1, 2, 3, 4 WITH NO DATA"
    )
    timed(
        t, "refresh_1m", lambda: cur.execute("CALL refresh_continuous_aggregate('telemetry_1m', NULL, NULL)")
    )
    cur.execute(
        "CREATE MATERIALIZED VIEW telemetry_1h WITH (timescaledb.continuous) AS "
        "SELECT time_bucket(INTERVAL '1 hour', bucket) AS bucket, organization_id, device_id, metric_id, "
        "min(min) AS min, max(max) AS max, sum(sum) AS sum, sum(count) AS count, sum(sum_sq) AS sum_sq "
        "FROM telemetry_1m GROUP BY 1, 2, 3, 4 WITH NO DATA"
    )
    timed(
        t, "refresh_1h", lambda: cur.execute("CALL refresh_continuous_aggregate('telemetry_1h', NULL, NULL)")
    )
    for view in ("telemetry_1m", "telemetry_1h"):  # fixed identifiers below, not input
        n = int(one(cur, f"SELECT count(*) FROM {view}"))  # noqa: S608
        mat = one(
            cur,
            "SELECT format('%%I.%%I', materialization_hypertable_schema, materialization_hypertable_name) "
            "FROM timescaledb_information.continuous_aggregates WHERE view_name = %s",
            (view,),
        )
        cur.execute(f"VACUUM ANALYZE {mat}")
        unc = size(cur, mat)
        cur.execute(f"ALTER MATERIALIZED VIEW {view} SET (timescaledb.compress = true)")
        cur.execute(f"SELECT count(compress_chunk(c)) FROM show_chunks('{mat}') c")  # noqa: S608
        r[view] = {
            "rows": n,
            "uncompressed_bytes_per_row": round(unc / n, 1),
            "compressed_bytes_per_row": round(size(cur, mat) / n, 1),
        }
    guard.check(db_size(cur))

    # Per-shape compression sample: how sensitive compression is to the signal.
    r["per_shape_compressed_bytes_per_point"] = {}
    for name, expr in SHAPES.items():
        tbl = f"shape_{name}"
        cur.execute(SCHEMA.format(t=tbl))
        cur.execute(
            f"INSERT INTO {tbl} (organization_id, device_id, metric_id, event_time, value, ingested_at) "
            f"SELECT dv.organization_id, dv.device_id, dm.metric_id, ts.t, {expr}, ts.t "
            + ROWS_FROM.format(samples=SAMPLES, step=STEP_S)
            + " WHERE dm.k = 0 AND dv.n < %s",
            (SHAPE_DEVICES,),
        )
        n = int(one(cur, f"SELECT count(*) FROM {tbl}"))  # noqa: S608
        cur.execute(f"SELECT count(compress_chunk(c)) FROM show_chunks('{tbl}') c")  # noqa: S608
        r["per_shape_compressed_bytes_per_point"][name] = round(size(cur, tbl) / n, 2)
        guard.check(db_size(cur))
    r["scratch_db_bytes_final"] = db_size(cur)
    return r


def rollup_horizon(cur: psycopg.Cursor[Any], guard: DiskGuard) -> dict[str, Any]:
    """MX-1b: 1-minute rollup rows at steady-state segment sizes (100 series x 7 days, 10 h chunks, the default
    continuous-aggregate chunk for 1 h raw chunks). MX-1's 2 h sample had only 120 rows per series."""
    series, days = 100, 7
    cur.execute(
        "CREATE TABLE rollup_1m (bucket timestamptz NOT NULL, organization_id uuid NOT NULL, device_id uuid NOT NULL, "
        "metric_id uuid NOT NULL, min float8, max float8, sum float8, count bigint, sum_sq float8)"
    )
    cur.execute("SELECT create_hypertable('rollup_1m', by_range('bucket', INTERVAL '10 hours'))")
    cur.execute(
        "ALTER TABLE rollup_1m SET (timescaledb.compress, "
        "timescaledb.compress_segmentby = 'organization_id, device_id, metric_id', "
        "timescaledb.compress_orderby = 'bucket DESC')"
    )
    # 30 samples per minute of a noisy sine (0.01 resolution), aggregated as the real rollup would be.
    cur.execute(
        "INSERT INTO rollup_1m SELECT x.b, s.org, s.dev, s.met, x.v - 0.3 - random()*0.1, x.v + 0.3 + random()*0.1, "
        "x.v*30 + (random()-0.5), 30, x.v*x.v*30 + random() "
        "FROM (SELECT g, gen_random_uuid() AS org, gen_random_uuid() AS dev, gen_random_uuid() AS met "
        "      FROM generate_series(1, %s) g) s "
        "CROSS JOIN LATERAL generate_series(0, %s * 1440 - 1) m "
        "CROSS JOIN LATERAL (SELECT TIMESTAMPTZ '2026-12-01 00:00:00+00' + make_interval(mins => m) AS b, "
        "  round((20 + 5*sin(2*pi()*m/720.0 + s.g))::numeric, 2)::float8 AS v) x",
        (series, days),
    )
    rows = int(one(cur, "SELECT count(*) FROM rollup_1m"))
    cur.execute("VACUUM ANALYZE rollup_1m")
    unc = size(cur, "rollup_1m")
    cur.execute("SELECT count(compress_chunk(c)) FROM show_chunks('rollup_1m') c")
    guard.check(db_size(cur))
    return {
        "series": series,
        "days": days,
        "rows": rows,
        "rows_per_series_per_chunk": 600,
        "uncompressed_bytes_per_row": round(unc / rows, 1),
        "compressed_bytes_per_row": round(size(cur, "rollup_1m") / rows, 1),
    }


def backup_restore(password: str, guard: DiskGuard, r: dict[str, Any]) -> None:
    """C-12.5: logical backup of the compressed DB, restore into an empty DB, verify counts and checksums."""
    env = ["-e", f"PGPASSWORD={password}"]
    t = r["timings_s"]
    started = time.perf_counter()
    docker("exec", *env, NAME, "pg_dump", "-U", "postgres", "-Fc", "-f", "/tmp/mx1.dump", "mx1")
    t["pg_dump"] = round(time.perf_counter() - started, 2)
    r["dump_bytes"] = int(docker("exec", NAME, "stat", "-c", "%s", "/tmp/mx1.dump"))
    psql = ["exec", *env, NAME, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-qAt"]
    docker(*psql, "-d", "postgres", "-c", "CREATE DATABASE mx1_restore")
    docker(
        *psql,
        "-d",
        "mx1_restore",
        "-c",
        "CREATE EXTENSION IF NOT EXISTS timescaledb; SELECT timescaledb_pre_restore();",
    )
    started = time.perf_counter()
    docker("exec", *env, NAME, "pg_restore", "-U", "postgres", "-d", "mx1_restore", "/tmp/mx1.dump")
    t["pg_restore"] = round(time.perf_counter() - started, 2)
    docker(*psql, "-d", "mx1_restore", "-c", "SELECT timescaledb_post_restore();")
    check = (
        "SELECT (SELECT count(*) FROM telemetry_points) || ':' || "
        "(SELECT round(sum(value)::numeric, 2) FROM telemetry_points) || ':' || "
        "(SELECT count(*) FROM telemetry_1m) || ':' || (SELECT count(*) FROM telemetry_1h)"
    )
    original = docker(*psql, "-d", "mx1", "-c", check)
    restored = docker(*psql, "-d", "mx1_restore", "-c", check)
    r["restore_verified"] = original == restored
    r["restore_check"] = {"original": original, "restored": restored}
    guard.check(r["scratch_db_bytes_final"] + r["dump_bytes"])


def wait_ready(conninfo: str) -> psycopg.Connection[Any]:
    for _ in range(90):
        try:
            conn = psycopg.connect(conninfo, autocommit=True)
            if one(conn.cursor(), "SELECT count(*) FROM pg_extension WHERE extname = 'timescaledb'") == 1:
                return conn
            conn.close()
        except psycopg.OperationalError:
            pass
        time.sleep(2)
    raise RuntimeError("scratch database did not become ready")


def main() -> int:
    guard = DiskGuard(Path("C:/" if platform.system() == "Windows" else "/"))
    guard.start()
    free_at_start = guard.free_bytes()
    if docker("ps", "-a", "--filter", f"name=^{NAME}$", "--format", "{{.Names}}"):
        print(f"{NAME} already exists; refusing to reuse it", file=sys.stderr)
        return 1
    password = secrets.token_urlsafe(24)
    image = lock_value("postgres_image")
    docker(
        "run", "-d", "--name", NAME, "-v", f"{VOLUME}:/var/lib/postgresql", "-p", f"127.0.0.1:{PORT}:5432",
        "-e", f"POSTGRES_PASSWORD={password}", "-e", "POSTGRES_DB=mx1", "-e", "TIMESCALEDB_TELEMETRY=off",
        "-e", "TS_TUNE_MEMORY=4GB", "-e", "TS_TUNE_NUM_CPUS=4",
        image, "postgres", "-c", "timescaledb.telemetry_level=off",
    )  # fmt: skip
    try:
        conninfo = (
            f"host=127.0.0.1 port={PORT} dbname=mx1 user=postgres password={password} connect_timeout=3"
        )
        with wait_ready(conninfo) as conn:
            cur = conn.cursor()
            settings = {
                k: one(cur, f"SHOW {k}")
                for k in (
                    "server_version",
                    "shared_buffers",
                    "max_wal_size",
                    "work_mem",
                    "timescaledb.telemetry_level",
                )
            }
            settings["timescaledb"] = one(
                cur, "SELECT extversion FROM pg_extension WHERE extname = 'timescaledb'"
            )
            results: dict[str, Any]
            if "--rollup-horizon" in sys.argv:
                results = {"mx1b_rollup_1m": rollup_horizon(cur, guard)}
                out_name = "MX-1b-results.json"
            else:
                results = measure(cur, guard)
                out_name = "MX-1-results.json"
        partial = REPO / "docs" / "measurements" / "MX-1-results.partial.json"
        partial.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(
            json.dumps(results, indent=2) + "\n", encoding="utf-8"
        )  # survives a backup failure
        if out_name == "MX-1-results.json":
            backup_restore(password, guard, results)
        partial.unlink()
    finally:
        subprocess.run(["docker", "rm", "-f", NAME], capture_output=True, check=False)  # noqa: S603, S607
        subprocess.run(["docker", "volume", "rm", VOLUME], capture_output=True, check=False)  # noqa: S603, S607
    results.update(
        {
            "experiment": "MX-1",
            "run_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "image": image,
            "settings": settings,
            "host": {
                "os": platform.platform(),
                "docker_cpus": docker("info", "--format", "{{.NCPU}}"),
                "docker_mem_bytes": docker("info", "--format", "{{.MemTotal}}"),
            },
            "free_disk_gib_at_start": round(free_at_start / GIB, 1),
            "dataset": None
            if out_name != "MX-1-results.json"
            else {
                "devices": DEVICES,
                "metrics_per_device": METRICS,
                "samples_per_series": SAMPLES,
                "interval_s": STEP_S,
                "timestamp_jitter_ms": 50,
                "chunk_interval": "1 hour",
            },
            "scratch_destroyed": not docker(
                "ps", "-a", "--filter", f"name=^{NAME}$", "--format", "{{.Names}}"
            ),
        }
    )
    out = REPO / "docs" / "measurements" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
