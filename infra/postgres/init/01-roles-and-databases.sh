#!/bin/sh
# First-start initialisation (runs once, as the PostgreSQL superuser, on an empty data volume).
# Creates the cluster-level objects that migrations cannot: roles, databases, extensions (ADR-0005, ADR-0004 C-4.2).
# Everything inside the schema is created by Alembic migrations as iotn_owner.
set -eu
: "${IOTN_DB_OWNER_PASSWORD:?required}" "${IOTN_DB_APP_PASSWORD:?required}" "${IOTN_DB_PLATFORM_PASSWORD:?required}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_pw="$IOTN_DB_OWNER_PASSWORD" -v app_pw="$IOTN_DB_APP_PASSWORD" -v platform_pw="$IOTN_DB_PLATFORM_PASSWORD" <<'SQL'
CREATE ROLE iotn_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'owner_pw';
CREATE ROLE iotn_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_pw';
CREATE ROLE iotn_platform LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS PASSWORD :'platform_pw';
CREATE DATABASE iotnexus OWNER iotn_owner;
CREATE DATABASE iotn_test_main OWNER iotn_owner;
SQL

# Same setup for the dev database and the isolated test database (TEST_STRATEGY §1 item 6).
for db in iotnexus iotn_test_main; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<'SQL'
CREATE EXTENSION IF NOT EXISTS timescaledb VERSION '2.32.2';
CREATE EXTENSION IF NOT EXISTS citext VERSION '1.8';
ALTER SCHEMA public OWNER TO iotn_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO iotn_app, iotn_platform;
SQL
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" -c \
    "REVOKE CONNECT, TEMPORARY ON DATABASE \"$db\" FROM PUBLIC; GRANT CONNECT ON DATABASE \"$db\" TO iotn_owner, iotn_app, iotn_platform;"
done
