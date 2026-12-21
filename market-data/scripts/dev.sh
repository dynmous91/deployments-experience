#!/bin/sh
# Starts the local database and runs the service against the real exchanges. Replaces a copy that
# is already running, after the new one is built, so that recording pauses only briefly. Also builds
# the page, if it is missing or older than its code.
set -eu
. "$(dirname "$0")/common.sh"
[ -f .env ] || cp .env.example .env
docker compose up -d --wait
set -a
. ./.env
set +a
GIT_REVISION=$(git -C "$APP_DIR" describe --always --dirty --exclude '*' 2>/dev/null || echo unknown)
export GIT_REVISION
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-local}" LOG_DIR="${LOG_DIR:-data/logs}"
stop=$PWD/scripts/stop.sh

# Without the page the service still starts and reports ready, but customers get "not found".
cd "$APP_DIR/web"
page=dist/index.html
if [ ! -f "$page" ] || [ -n "$(find src public index.html package-lock.json -newer "$page" 2>/dev/null | head -n 1)" ]; then
  # The version that "engines" in package.json asks for.
  if node -e 'const [a, b] = process.versions.node.split("."); process.exit(a > 22 || (a == 22 && b >= 12) ? 0 : 1)' 2>/dev/null; then
    npm ci
    npm run build
  elif [ -f "$page" ]; then
    echo "The page is older than its code. Building it needs Node 22.12 or newer; continuing with the old page." >&2
  else
    echo "The page is not built, and building it needs Node 22.12 or newer; this is $(node -v 2>/dev/null || echo "no Node at all")." >&2
    echo "Install it, or run the service without Node and Rust: sh market-data/scripts/deploy.sh" >&2
    exit 1
  fi
fi

cd "$APP_DIR/service"
cargo build --release
./target/release/market-data migrate
sh "$stop"
exec ./target/release/market-data serve
