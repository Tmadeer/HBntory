#!/bin/sh
# Runs once, when the PostgreSQL data volume is created (docker-entrypoint-initdb.d).
# Creates the read-only login role used by product_mcp_server (docs/DECISIONS.md ADR-004).
#
# Table-level SELECT grants (branches, stock only; never users) are applied by the
# backoffice migration 0002, because the tables do not exist yet at this point.
set -eu

: "${DB_READONLY_USER:?DB_READONLY_USER is not set}"
: "${DB_READONLY_PASSWORD:?DB_READONLY_PASSWORD is not set}"

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" \
     --dbname "$POSTGRES_DB" \
     -v ro_user="$DB_READONLY_USER" \
     -v ro_password="$DB_READONLY_PASSWORD" \
     -v db_name="$POSTGRES_DB" <<'EOSQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'ro_user', :'ro_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'ro_user')
\gexec

ALTER ROLE :"ro_user" SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE :"db_name" TO :"ro_user";
GRANT USAGE ON SCHEMA public TO :"ro_user";
REVOKE CREATE ON SCHEMA public FROM :"ro_user";
EOSQL

echo "Read-only role '$DB_READONLY_USER' is ready."
