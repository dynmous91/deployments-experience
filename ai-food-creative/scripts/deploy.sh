#!/bin/sh
# Runs AI food creative as its production containers on this machine, and returns to the previous
# version if the new one does not work. A release is the pair of images, service and AI, with one revision.
#
#   sh ai-food-creative/scripts/deploy.sh             build the code, publish the catalog and run it
#   sh ai-food-creative/scripts/deploy.sh rollback    return to the pair before
#   sh ai-food-creative/scripts/deploy.sh suggest     let the 4B model read unknown ingredient lines now (slow)
#
# After a release, the same reading starts in the background, as scripts/dev.sh of the code does: without
# saved answers, each new grocery list waits for the 4B model, which took 10-90 s in a test.
#
# Every attempt is recorded in data/deployments.jsonl, which Grafana shows as annotations.
set -eu
. "$(dirname "$0")/common.sh"

service_image=ai-food-creative-service
ai_image=ai-food-creative-ai

image_id() { docker image inspect -f '{{.Id}}' "$1" 2>/dev/null || true; }
revision() { r=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$1" 2>/dev/null || true); echo "${r:-unknown}"; }
running_id() {
  container=$(docker compose --profile app ps -q food-service)
  [ -z "$container" ] || docker inspect -f '{{.Image}}' "$container"
}

# The Mac as containers see it. Docker Desktop passes it on to 127.0.0.1, where the models listen.
model_host_ip() {
  docker run --rm --entrypoint getent "$service_image:local" ahostsv4 host.docker.internal 2>/dev/null | awk 'NR==1{print $1}'
}

start() {
  FOOD_SERVICE_IMAGE=$service_image:$1 FOOD_AI_IMAGE=$ai_image:$1 \
    docker compose --profile app up -d --wait --no-build food-ai food-service
}

# Started is not the same as working. This asks for what users and the operator need.
works() {
  tries=0
  until curl -fs --max-time 3 http://127.0.0.1:8190/ | grep -q "<title>" &&
    curl -fs --max-time 3 http://127.0.0.1:8190/health | grep -q '"catalogVersion"' &&
    curl -fs --max-time 3 -H 'x-demo-user: 1' http://127.0.0.1:8190/v1/options | grep -q '{' &&
    curl -fs --max-time 5 http://127.0.0.1:8191/metrics | grep -q '^mealplan_database_up 1'; do
    tries=$((tries + 1))
    [ "$tries" -lt 20 ] || { echo "The page, the catalog, the API or the database connection does not work." >&2; return 1; }
    sleep 2
  done
}

id=$(date -u +%Y%m%dT%H%M%SZ)-$$
action=deploy outcome=failed from= to=
record() {
  printf '{"time":"%s","id":"%s","environment":"%s","service":"ai-food-creative","action":"%s","outcome":"%s","fromRevision":"%s","toRevision":"%s","fromImage":"%s","toImage":"%s"}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$id" "$DEPLOYMENT_ENVIRONMENT" "$action" "$outcome" \
    "$([ -z "$from" ] || revision "$from")" "$([ -z "$to" ] || revision "$to")" "$from" "$to" >> data/deployments.jsonl
}

# $1: empty to wait for it, -d to run it in the background.
suggest() {
  docker compose --profile app run $1 --rm --no-deps \
    -e INGREDIENT_GATEWAY_URL="http://$MODEL_HOST_IP:8096/v1" -e INGREDIENT_MODEL=qwen3.5-4b \
    --entrypoint with-log-file food-pipeline pipeline suggest
}

case "${1:-}" in
  suggest)
    MODEL_HOST_IP=$(model_host_ip); export MODEL_HOST_IP
    suggest ""; exit ;;
  rollback|"") ;;
  *) echo "usage: deploy.sh [rollback|suggest]" >&2; exit 2 ;;
esac

trap record EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
from=$(running_id)

if [ "${1:-}" = rollback ]; then
  action=rollback
  to=$(image_id "$service_image:previous")
  [ -n "$to" ] || { echo "There is no previous version." >&2; exit 1; }
  [ "$to" != "$from" ] || { echo "The previous version is already running; none older is kept." >&2; exit 1; }
  MODEL_HOST_IP=$(model_host_ip); export MODEL_HOST_IP
  # Schema changes only ever add, so the older pair works with the newer schema; the pipeline is not run.
  if start previous && works; then
    outcome=succeeded; echo "The previous version is running: $(revision "$to")"; exit 0
  fi
  docker compose --profile app logs --tail 20 food-service food-ai >&2
  exit 1
fi

# Keep what runs now, so a failure can return to it.
if [ -n "$from" ]; then
  docker tag "$from" "$service_image:replaced"
  ai_from=$(docker inspect -f '{{.Image}}' "$(docker compose --profile app ps -q food-ai)")
  docker tag "$ai_from" "$ai_image:replaced"
fi
GIT_REVISION=$(git -C "$APP_DIR" describe --always --dirty 2>/dev/null ||
  { cd "$APP_DIR" && find app/src app/Cargo.lock ai web/src database contracts catalog -type f \
      -not -path '*/__pycache__/*' -not -path '*/.venv/*' -print0 | sort -z | xargs -0 cat | shasum | cut -c1-12; })
export GIT_REVISION
echo "Building revision $GIT_REVISION"
FOOD_SERVICE_IMAGE=$service_image:local FOOD_AI_IMAGE=$ai_image:local docker compose --profile app build food-service food-ai
to=$(image_id "$service_image:local")

MODEL_HOST_IP=$(model_host_ip); export MODEL_HOST_IP
[ -n "$MODEL_HOST_IP" ] || { echo "Could not find the address of this machine as containers see it." >&2; exit 1; }
for port in 8093 8095; do
  curl -fs --max-time 3 "http://127.0.0.1:$port/health" >/dev/null ||
    echo "NOTE: no model on port $port. Plans use the basic method until scripts/models.sh runs." >&2
done

# Before anything stops: a failed schema update or catalog check leaves the running version alone.
docker compose up -d --wait food-postgres
echo "Publishing the catalog"
FOOD_SERVICE_IMAGE=$service_image:local docker compose --profile app run --rm --no-deps food-pipeline

if start local && works; then
  outcome=succeeded
  # Deploying the same version again must not replace the one to return to.
  if [ -n "$from" ] && [ "$from" != "$to" ]; then
    docker tag "$service_image:replaced" "$service_image:previous"
    docker tag "$ai_image:replaced" "$ai_image:previous"
  fi
  if curl -fs --max-time 3 http://127.0.0.1:8096/health >/dev/null; then
    suggest -d >/dev/null && echo "The 4B model reads unknown ingredient lines in the background (data/logs/pipeline.log)"
  else
    echo "NOTE: the ingredient model is not running; grocery lists will wait for it. Start scripts/models.sh" >&2
  fi
  echo "Running $GIT_REVISION"
  echo "  Plan meals:          http://127.0.0.1:8190"
  echo "  Review ingredients:  http://127.0.0.1:8191"
  echo "  Dashboards:          http://127.0.0.1:3001/d/ai-food-creative (service, ETL)  ...-llm (local AI)"
  echo "                       http://127.0.0.1:3001/d/ai-food-creative-logs  ...-llm-logs (logs)"
  exit 0
fi
echo "The new version does not work. Its last lines:" >&2
docker compose --profile app logs --tail 20 food-service food-ai >&2
if [ -n "$from" ]; then
  start replaced && outcome=returned && echo "The version before is running again: $(revision "$from")" >&2
else
  docker compose --profile app stop food-service food-ai
fi
exit 1
