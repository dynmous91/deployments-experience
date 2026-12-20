#!/bin/sh
# Proves that scripts/deploy.sh replaces, refuses and returns to versions as it promises.
# For CI: it replaces whatever copy of the service runs here.
#
#   sh market-data/scripts/deploy-test.sh market-data:ci
set -eu
cd "$(dirname "$0")/.."
# The service that is deployed, and the description of everything that runs.
APP_DIR=$(cd "${APP_DIR:-../../market-data}" && pwd)
export APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$PWD/../compose.yaml}"
good=$1
next=market-data:test-next
broken=market-data:test-broken

fail() { echo "FAILED: $1" >&2; exit 1; }
# A variant of the good image; its revision label tells them apart. Docker's own builder is named
# after the context, and unlike others it sees local images.
variant() { printf 'FROM %s\n%s\n' "$good" "$2" | docker build --builder "$(docker context show)" -q -t "$1" - >/dev/null; }
runs() {
  found=$(docker inspect -f '{{.Image}}' "$(docker compose --profile app ps -q service)")
  [ "$found" = "$(docker image inspect -f '{{.Id}}' "$1")" ] || fail "$2"
  echo "ok: $2"
}
last_outcome() { tail -n 1 data/deployments.jsonl | grep -q "\"outcome\":\"$1\"" || fail "recorded as $1"; }

variant "$next" 'LABEL org.opencontainers.image.revision=test-next'
# Starts and reports ready, but has no page.
variant "$broken" 'LABEL org.opencontainers.image.revision=test-broken
USER root
RUN rm /app/page/index.html
USER app'

IMAGE=$good sh scripts/deploy.sh
runs "$good" "a first version is deployed"
IMAGE=$next sh scripts/deploy.sh
IMAGE=$next sh scripts/deploy.sh
runs "$next" "a second version replaces it, twice"
if IMAGE=$broken sh scripts/deploy.sh; then fail "a version without a page is refused"; fi
last_outcome returned
runs "$next" "a version without a page is refused and the one before returns"
sh scripts/deploy.sh rollback
last_outcome succeeded
runs "$good" "rollback still finds the first version"
if sh scripts/deploy.sh rollback; then fail "a second rollback has nowhere to go"; fi
runs "$good" "a second rollback changes nothing and says so"
