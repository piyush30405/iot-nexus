#!/usr/bin/env bash
# ADR-0004 C-4.5: rehearse a TimescaleDB extension update on a copy with data.
#
# Usage: infra/rehearsals/timescaledb-extension-update.sh FROM_IMAGE TO_IMAGE
#   Both images must be pinned by digest (image:tag@sha256:...).
#
# Safety (I-1: synthetic data in isolated, disposable resources only):
# - Uses its own uniquely named container and volume (prefix iotn-c45-) and removes
#   only those on exit. It never touches the project's volumes or containers.
# - --network none: no network at all (no telemetry, nothing reachable); no ports published.
# - Trust authentication is safe here only because nothing can connect from outside the container.
# - Data is synthetic, about 260k rows; well inside the disk guard's limits.
set -euo pipefail

FROM_IMAGE=${1:?FROM image (pinned by digest)}
TO_IMAGE=${2:?TO image (pinned by digest)}
for img in "$FROM_IMAGE" "$TO_IMAGE"; do
  [[ "$img" == *@sha256:* ]] || { echo "image must be pinned by digest: $img" >&2; exit 2; }
done

RUN_ID="iotn-c45-$(date +%s)-$$"
VOL="$RUN_ID-data"
CTR="$RUN_ID-db"

cleanup() {
  docker rm -f "$CTR" >/dev/null 2>&1 || true
  docker volume rm "$VOL" >/dev/null 2>&1 || true
}
trap cleanup EXIT

start_db() {
  docker run -d --name "$CTR" --network none \
    -e POSTGRES_HOST_AUTH_METHOD=trust -e TIMESCALEDB_TELEMETRY=off \
    -v "$VOL":/var/lib/postgresql "$1" \
    postgres -c timescaledb.telemetry_level=off >/dev/null
  for _ in $(seq 1 60); do
    if docker exec "$CTR" pg_isready -U postgres -q 2>/dev/null \
       && docker exec "$CTR" psql -X -U postgres -tAc 'select 1' >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "database did not become ready" >&2; docker logs --tail 30 "$CTR" >&2; exit 1
}

# -X: skip psqlrc. ALTER EXTENSION ... UPDATE must be the first command in its session.
sql() { docker exec -i "$CTR" psql -X -v ON_ERROR_STOP=1 -U postgres -d rehearsal -qtA "$@"; }

FINGERPRINT_SQL="
select 'ext=' || extversion from pg_extension where extname = 'timescaledb';
select 'rows=' || count(*) || ' sum=' || round(sum(value)::numeric, 6) from telemetry;
select 'raw_md5=' || md5(string_agg(device_id || '|' || ts || '|' || value, ',' order by device_id, ts)) from telemetry;
select 'cagg_md5=' || md5(string_agg(device_id || '|' || bucket || '|' || n || '|' || round(avg_v::numeric, 9), ',' order by device_id, bucket)) from telemetry_1h;
select 'chunks=' || count(*) || ' compressed=' || count(*) filter (where is_compressed) from timescaledb_information.chunks where hypertable_name = 'telemetry';
"

echo "== 1. start FROM image and load synthetic data"
docker volume create "$VOL" >/dev/null
start_db "$FROM_IMAGE"
docker exec "$CTR" createdb -U postgres rehearsal
sql <<'SQL'
create extension if not exists timescaledb;
create table telemetry (device_id int not null, ts timestamptz not null, value double precision not null);
select create_hypertable('telemetry', by_range('ts', interval '7 days'));
insert into telemetry
  select d, timestamptz '2026-11-01' + (i * interval '5 minutes'), sin(i * 0.01 + d) * 100 + d
  from generate_series(1, 30) d, generate_series(0, 8639) i;
create materialized view telemetry_1h with (timescaledb.continuous) as
  select device_id, time_bucket('1 hour', ts) as bucket, count(*) as n, avg(value) as avg_v
  from telemetry group by device_id, bucket with no data;
call refresh_continuous_aggregate('telemetry_1h', null, null);
alter table telemetry set (timescaledb.compress, timescaledb.compress_segmentby = 'device_id');
select count(compress_chunk(c)) from show_chunks('telemetry', older_than => timestamptz '2026-11-22') c;
SQL
BEFORE=$(sql -c "$FINGERPRINT_SQL")
echo "$BEFORE"

echo "== 2. stop, start TO image on the same data (extension not yet updated)"
docker stop -t 30 "$CTR" >/dev/null && docker rm "$CTR" >/dev/null
start_db "$TO_IMAGE"
sql -c "select 'ext_still=' || installed_version || ' available=' || default_version from pg_available_extensions where name = 'timescaledb';"

echo "== 3. ALTER EXTENSION timescaledb UPDATE (first command of a fresh session)"
docker exec "$CTR" psql -X -v ON_ERROR_STOP=1 -U postgres -d rehearsal -qc 'ALTER EXTENSION timescaledb UPDATE;'
AFTER=$(sql -c "$FINGERPRINT_SQL")
echo "$AFTER"

echo "== 4. verify the data and features still work after the update"
sql <<'SQL'
insert into telemetry values (1, timestamptz '2026-11-30 23:59', 42);
call refresh_continuous_aggregate('telemetry_1h', timestamptz '2026-11-30', timestamptz '2026-12-01');
select count(decompress_chunk(c)) from show_chunks('telemetry', older_than => timestamptz '2026-11-08') c;
select count(compress_chunk(c, if_not_compressed => true)) from show_chunks('telemetry', older_than => timestamptz '2026-11-22') c;
SQL
POST=$(sql -c "select 'post_rows=' || count(*) from telemetry; select 'post_cagg_n=' || sum(n) from telemetry_1h;")
echo "$POST"

echo "== result"
diff <(echo "$BEFORE" | grep -v '^ext=') <(echo "$AFTER" | grep -v '^ext=') >/dev/null \
  || { echo "FAIL: data fingerprint changed across the update" >&2; exit 1; }
[[ "$(echo "$BEFORE" | grep '^ext=')" != "$(echo "$AFTER" | grep '^ext=')" ]] \
  || { echo "FAIL: extension version did not change" >&2; exit 1; }
[[ "$POST" == *"post_rows=259201"*"post_cagg_n=259201"* ]] \
  || { echo "FAIL: post-update write/refresh check: $POST" >&2; exit 1; }
echo "PASS: $(echo "$BEFORE" | grep '^ext=') -> $(echo "$AFTER" | grep '^ext='); raw data, compressed chunks and continuous aggregate identical; writes, refresh and (de)compression work after update"
