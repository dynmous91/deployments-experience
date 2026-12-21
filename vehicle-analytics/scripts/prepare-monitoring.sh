#!/bin/sh
# Prepares what the monitoring of this project needs: the folder for backup results and its database
# (with the account that measures it, created by db/local-accounts.sql). ../../scripts/monitoring.sh
# runs this for every project that has one. Safe to repeat.
set -eu
. "$(dirname "$0")/common.sh"
# Docker would create a missing folder as another user.
mkdir -p data/metrics
docker compose up -d --wait vehicle-postgres
# A database created before db/local-accounts.sql existed has no monitoring account yet.
docker compose exec -T vehicle-postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d vehicle_analytics <<'SQL'
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'monitoring') THEN
        CREATE ROLE monitoring LOGIN PASSWORD 'local-monitoring' IN ROLE pg_monitor;
    END IF;
END $$;
SQL
