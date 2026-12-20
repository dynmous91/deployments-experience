#!/bin/sh
# Starts the local database and runs the service against the real exchanges. Replaces a copy that
# is already running, after the new one is built, so that recording pauses only briefly.
set -eu
cd "$(dirname "$0")/.."
# The service that is deployed, and the description of everything that runs.
APP_DIR=$(cd "${APP_DIR:-../../market-data}" && pwd)
export APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$PWD/../compose.yaml}"
[ -f .env ] || cp .env.example .env
docker compose up -d --wait
set -a
. ./.env
set +a
GIT_REVISION=$(git -C "$APP_DIR" describe --always --dirty --exclude '*' 2>/dev/null || echo unknown)
export GIT_REVISION
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-local}" LOG_DIR="${LOG_DIR:-data/logs}"
stop=$PWD/scripts/stop.sh
cd "$APP_DIR/service"
cargo build --release
./target/release/market-data migrate
sh "$stop"
exec ./target/release/market-data serve
