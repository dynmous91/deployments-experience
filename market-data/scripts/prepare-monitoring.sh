#!/bin/sh
# Prepares what the monitoring of this project needs: its folders, its database, and the account that
# measures it. ../scripts/monitoring.sh runs this for every project that has one. Safe to repeat.
set -eu
. "$(dirname "$0")/common.sh"
# Docker would create missing folders as another user.
mkdir -p data/metrics "$APP_DIR/service/data/logs"
docker compose up -d --wait postgres
docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U market_admin -d market < db/monitoring-account.sql
