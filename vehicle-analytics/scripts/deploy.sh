#!/bin/sh
# Runs vehicle analytics as its production containers on this machine, and returns to the previous
# version if the new one does not work.
#
#   sh vehicle-analytics/scripts/deploy.sh                    build the code and run it
#   VEHICLE_IMAGE=registry/name:v1 sh vehicle-analytics/scripts/deploy.sh   run an image already built
#   sh vehicle-analytics/scripts/deploy.sh rollback           return to the version before
#
# Every attempt is a line in data/deployments.jsonl, which Alloy sends to Loki and the dashboard
# shows; data/metrics/deployments.prom gives Prometheus the counts for the delivery measurements.
set -eu
. "$(dirname "$0")/common.sh"
if [ -z "${DEPLOYMENT_ENVIRONMENT:-}" ] && [ -f .env ]; then
  DEPLOYMENT_ENVIRONMENT=$(sed -n 's/^DEPLOYMENT_ENVIRONMENT=//p' .env)
fi
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-local}"
# The version to return to. Changes only after a different version has proved to work.
previous=vehicle-analytics:previous
# What ran when this deployment began. The tag keeps Docker from deleting it.
replaced=vehicle-analytics:replaced
roles="vehicle-server vehicle-worker"

say() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }
image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }
running_id() {
  container=$(docker compose --profile app ps -q vehicle-server)
  [ -z "$container" ] || docker inspect -f '{{.Image}}' "$container"
}
revision() {
  found=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$1" 2>/dev/null || true)
  echo "${found:-unknown}"
}

# shellcheck disable=SC2086
start() { VEHICLE_IMAGE=$1 docker compose --profile app up -d --wait --no-deps --no-build $roles; }

# "Started" is not "works". Asks what owners, the platform and the operator need, from inside each
# container: the page, the owner list, the input port's refusal of a missing token, and that both
# programs reach the database.
works() {
  # shellcheck disable=SC2016
  docker compose --profile app exec -T vehicle-server sh -c '
    get() { curl -fs --max-time 3 "$1"; }
    tries=0
    until get http://127.0.0.1:8100/ | grep -q "<title>" &&
      get http://127.0.0.1:8100/v1/demo/owners | grep -q "\[" &&
      [ "$(curl -s -o /dev/null -w "%{http_code}" -X POST http://127.0.0.1:8101/ingest/v1/batches)" = 401 ] &&
      get http://127.0.0.1:8102/metrics | grep -q "^vehicle_database_up 1"; do
      tries=$((tries + 1))
      [ "$tries" -lt 15 ] || { echo "Server: the page, the owner list, the input or the database does not work." >&2; exit 1; }
      sleep 2
    done' &&
  docker compose --profile app exec -T vehicle-worker sh -c '
    tries=0
    until curl -fs --max-time 3 http://127.0.0.1:8103/metrics | grep -q "^vehicle_database_up 1"; do
      tries=$((tries + 1))
      [ "$tries" -lt 15 ] || { echo "Worker: no database connection." >&2; exit 1; }
      sleep 2
    done'
}

last_lines() {
  # shellcheck disable=SC2086
  docker compose --profile app logs --no-log-prefix --tail 15 $roles >&2 || true
}

id=$(date -u +%Y%m%dT%H%M%SZ)-$$
began=$(date +%s)
action=deploy
outcome=failed
step=start
from=
to=
record() {
  mkdir -p data
  printf '{"time":"%s","service":"vehicle-analytics","id":"%s","environment":"%s","action":"%s","outcome":"%s","step":"%s","durationSeconds":%s,"fromRevision":"%s","toRevision":"%s","fromImage":"%s","toImage":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$id" "$DEPLOYMENT_ENVIRONMENT" "$action" "$outcome" "$step" "$(($(date +%s) - began))" \
    "$([ -z "$from" ] || revision "$from")" "$([ -z "$to" ] || revision "$to")" "$from" "$to" \
    >> data/deployments.jsonl
  # Counts for Prometheus (node-exporter's textfile collector), from the whole record.
  (umask 022 && mkdir -p data/metrics)
  python3 - data/deployments.jsonl > data/metrics/deployments.tmp <<'PY' && mv data/metrics/deployments.tmp data/metrics/deployments.prom
import calendar, json, sys, time
rows = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
def stamp(row):
    return calendar.timegm(time.strptime(row["time"], "%Y-%m-%dT%H:%M:%SZ"))
print("# HELP deployments_total Deployments and rollbacks of vehicle analytics, by result.")
print("# TYPE deployments_total counter")
counts = {}
for row in rows:
    key = (row["action"], row["outcome"])
    counts[key] = counts.get(key, 0) + 1
for (action, outcome), count in sorted(counts.items()):
    print(f'deployments_total{{service="vehicle-analytics",action="{action}",outcome="{outcome}"}} {count}')
done = [row for row in rows if row["outcome"] == "succeeded"]
if done:
    print("# HELP deployment_last_success_timestamp_seconds When the running version was put in place.")
    print("# TYPE deployment_last_success_timestamp_seconds gauge")
    print(f'deployment_last_success_timestamp_seconds{{service="vehicle-analytics"}} {stamp(done[-1])}')
    print("# HELP deployment_duration_seconds How long the last successful deployment or rollback took.")
    print("# TYPE deployment_duration_seconds gauge")
    print(f'deployment_duration_seconds{{service="vehicle-analytics"}} {done[-1].get("durationSeconds", 0)}')
failed = [row for row in rows if row["outcome"] in ("failed", "returned")]
if failed:
    print("# HELP deployment_last_failure_timestamp_seconds When a deployment or rollback last failed.")
    print("# TYPE deployment_last_failure_timestamp_seconds gauge")
    print(f'deployment_last_failure_timestamp_seconds{{service="vehicle-analytics"}} {stamp(failed[-1])}')
PY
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
  # The old image does not run `init`: schema changes only ever add, so it works with the new schema.
  step=verify
  say "Starting the previous version $(revision "$to")"
  if ! { start "$previous" && works; }; then
    echo "The previous version was started but does not work. Its last lines:" >&2
    last_lines
    exit 1
  fi
  outcome=succeeded
  say "The previous version is running: $(revision "$to")"
  exit 0
fi

[ -z "$from" ] || docker tag "$from" "$replaced"
step=build
if [ -n "${VEHICLE_IMAGE:-}" ]; then
  docker image inspect "$VEHICLE_IMAGE" >/dev/null 2>&1 || docker pull "$VEHICLE_IMAGE"
else
  GIT_REVISION=$(git -C "$VEHICLE_APP_DIR" describe --always --dirty --exclude '*' 2>/dev/null ||
    echo "local-$(find "$VEHICLE_APP_DIR/app/src" "$VEHICLE_APP_DIR/app/Cargo.lock" "$VEHICLE_APP_DIR/web/src" "$VEHICLE_APP_DIR/database" "$VEHICLE_APP_DIR/rules" -type f -exec cat {} + | shasum | cut -c1-10)")
  export GIT_REVISION
  say "Building revision $GIT_REVISION"
  docker compose --profile app build vehicle-server vehicle-simulator
fi
image=${VEHICLE_IMAGE:-vehicle-analytics:local}
to=$(image_id "$image")

# Before anything stops, so that a failed schema change leaves the running version alone.
step=migrate
say "Database and schema"
docker compose up -d --wait vehicle-postgres
VEHICLE_IMAGE=$image docker compose --profile app run --rm --no-deps vehicle-init

# A copy from dev.sh uses the same ports. Nothing is lost: confirmed data is in the database.
[ -n "$from" ] || sh scripts/stop.sh

step=verify
say "Starting server and worker"
if start "$image" && works; then
  outcome=succeeded
  # Deploying the same version again must not replace the one to return to.
  [ -z "$from" ] || [ "$from" = "$to" ] || docker tag "$replaced" "$previous"
  say "Running $(revision "$to")"
  # Demo tooling, not the service: a simulator that does not start is reported but fails nothing.
  if docker image inspect vehicle-simulator:local >/dev/null 2>&1; then
    docker compose --profile app up -d --wait --no-deps --no-build vehicle-simulator ||
      echo "The simulator did not start; the owner page cannot start simulated drives" >&2
  fi
  echo "Owner page: http://127.0.0.1:8100    Server: http://127.0.0.1:8102/metrics    Worker: http://127.0.0.1:8103/metrics"
  exit 0
fi
echo "The new version does not work. Its last lines:" >&2
last_lines
if [ -n "$from" ]; then
  start "$replaced"
  outcome=returned
  echo "The version before is running again: $(revision "$from")" >&2
else
  # shellcheck disable=SC2086
  docker compose --profile app stop $roles
  echo "There was no container to return to. Start the development copy with ../vehicle-analytics/scripts/dev.sh" >&2
fi
exit 1
