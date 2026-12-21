#!/bin/sh
# Runs the service as its production container on this machine, and returns to the previous
# version if the new one does not work.
#
#   sh market-data/scripts/deploy.sh                         build the code and run it
#   IMAGE=ghcr.io/owner/name:v1 sh market-data/scripts/deploy.sh   run an image that was already built
#   sh market-data/scripts/deploy.sh rollback                return to the version before
#
# Every attempt is recorded in data/deployments.jsonl.
set -eu
. "$(dirname "$0")/common.sh"
# Compose reads .env for the service; the record below must name the same environment.
if [ -z "${DEPLOYMENT_ENVIRONMENT:-}" ] && [ -f .env ]; then
  DEPLOYMENT_ENVIRONMENT=$(sed -n 's/^DEPLOYMENT_ENVIRONMENT=//p' .env)
fi
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-local}"
# The version to return to. Changes only after a different version has proved to work.
previous=market-data:previous
# What ran when this deployment began. The tag keeps Docker from deleting it.
replaced=market-data:replaced

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }

running_id() {
  container=$(docker compose --profile app ps -q service)
  [ -z "$container" ] || docker inspect -f '{{.Image}}' "$container"
}

label() { docker image inspect -f "{{index .Config.Labels \"$2\"}}" "$1" 2>/dev/null || true; }

revision() {
  found=$(label "$1" org.opencontainers.image.revision)
  echo "${found:-unknown}"
}

start() { IMAGE=$1 docker compose --profile app up -d --wait --no-deps --no-build service; }

# Ready only means started. This asks for what customers and the recorder need. The database
# answered the migration a moment ago, so a service that cannot use it is set up wrongly.
works() {
  # shellcheck disable=SC2016
  docker compose --profile app exec -T service sh -c '
    get() { curl -fs --max-time 3 "$1"; }
    tries=0
    until get http://127.0.0.1:8080/ | grep -q "<title>" &&
      get http://127.0.0.1:8080/v1/markets | grep -q "\"quotes\"" &&
      get http://127.0.0.1:9090/metrics | grep -q "^history_database_up 1"; do
      tries=$((tries + 1))
      [ "$tries" -lt 15 ] || { echo "The page, the prices or the database connection does not work." >&2; exit 1; }
      sleep 2
    done'
}

id=$(date -u +%Y%m%dT%H%M%SZ)-$$
action=deploy
outcome=failed
from=
to=
record() {
  mkdir -p data
  # ciRun is the GitHub run that built and tested the image; empty for one built here.
  printf '{"time":"%s","id":"%s","environment":"%s","action":"%s","outcome":"%s","fromRevision":"%s","toRevision":"%s","fromImage":"%s","toImage":"%s","ciRun":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$id" "$DEPLOYMENT_ENVIRONMENT" "$action" "$outcome" \
    "$([ -z "$from" ] || revision "$from")" "$([ -z "$to" ] || revision "$to")" "$from" "$to" \
    "$([ -z "$to" ] || label "$to" com.client.ci-run)" \
    >> data/deployments.jsonl
}
trap record EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

from=$(running_id)

if [ "${1:-}" = rollback ]; then
  action=rollback
  to=$(image_id "$previous")
  [ -n "$to" ] || { echo "There is no previous version." >&2; exit 1; }
  [ "$to" != "$from" ] || { echo "The previous version is already running; none older is kept." >&2; exit 1; }
  # The old image must not run `migrate`: it does not know newer migrations. They only ever add,
  # so the old version still works with the new schema.
  if ! { start "$previous" && works; }; then
    echo "The previous version was started but does not work. Its last lines:" >&2
    docker compose --profile app logs --tail 20 service >&2
    exit 1
  fi
  outcome=succeeded
  echo "The previous version is running: $(revision "$to")"
  exit 0
fi

[ -z "$from" ] || docker tag "$from" "$replaced"
if [ -n "${IMAGE:-}" ]; then
  docker image inspect "$IMAGE" >/dev/null 2>&1 || docker pull "$IMAGE"
else
  GIT_REVISION=$(git -C "$APP_DIR" describe --always --dirty --exclude '*' 2>/dev/null || echo unknown)
  export GIT_REVISION
  docker compose --profile app build service
fi
image=${IMAGE:-market-data:local}
to=$(image_id "$image")
# Before anything stops, so that a failed migration leaves the running version alone.
docker compose up -d --wait postgres
IMAGE=$image docker compose --profile app run --rm --no-deps migrate

# A copy from scripts/dev.sh uses the same ports. Nothing is lost: it stores its prices first.
[ -n "$from" ] || sh scripts/stop.sh

if start "$image" && works; then
  outcome=succeeded
  # Deploying the same version again must not replace the one to return to.
  [ -z "$from" ] || [ "$from" = "$to" ] || docker tag "$replaced" "$previous"
  echo "Running $(revision "$to"): http://127.0.0.1:8080    Status: http://127.0.0.1:9090/ops/status"
  exit 0
fi
echo "The new version does not work. Its last lines:" >&2
docker compose --profile app logs --tail 20 service >&2
if [ -n "$from" ]; then
  start "$replaced"
  outcome=returned
  echo "The version before is running again: $(revision "$from")" >&2
else
  docker compose --profile app stop service
  echo "There was no container to return to. Start the service with: sh market-data/scripts/dev.sh" >&2
fi
exit 1
