#!/bin/sh
# Owner role for the SECURITY DEFINER lookup functions (PHASE_2_PLAN §3.7, D-27, P2-4).
# NOLOGIN + BYPASSRLS: functions owned by it can read across tenants, but only the columns that
# migrations grant it explicitly, and only through functions whose EXECUTE is limited to iotn_app.
# iotn_owner is a member, so migrations can assign and drop function ownership (role attributes such as
# BYPASSRLS are never inherited through membership). Nobody can log in as it.
# Idempotent: also safe to run by hand on an existing volume (DEPLOYMENT_STRATEGY §4):
#   docker compose ... exec postgres sh /docker-entrypoint-initdb.d/02-definer-role.sh
set -eu
psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres <<'SQL'
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'iotn_definer') THEN
    CREATE ROLE iotn_definer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
  END IF;
END
$$;
GRANT iotn_definer TO iotn_owner WITH INHERIT TRUE, SET TRUE;
SQL
