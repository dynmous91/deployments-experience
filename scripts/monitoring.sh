#!/bin/sh
# Starts the dashboards, measurements, log storage and alerts of all projects. The services are not
# touched; the monitoring measures whichever copy answers.
#
#   sh scripts/monitoring.sh stop    stop them; what they stored stays
#
# To have alerts sent, put a webhook address in monitoring/alertmanager/webhook_url.
set -eu
top=$(cd "$(dirname "$0")/.." && pwd)
# The code of market-data, whose log files are collected. Found before the folder changes, so that a
# relative APP_DIR means what it means to the caller.
APP_DIR=$(cd "${APP_DIR:-$top/../market-data}" && pwd)
export APP_DIR
cd "$top"
# Measures the machine itself: monitoring/host/host_metrics.py.
pid_file=data/host-metrics.pid
stop_host() {
  pid=$(cat "$pid_file" 2>/dev/null || true)
  # The number may belong to another program since a restart of the machine.
  case $([ -z "$pid" ] || ps -o command= -p "$pid" || true) in
    *host_metrics.py*) kill "$pid" ;;
  esac
  rm -f "$pid_file"
}
# Every container of the profile "monitoring", also those of the projects; not the databases.
tools=$(docker compose --profile monitoring config --services | grep -vxF "$(docker compose config --services)")
if [ "${1:-}" = stop ]; then
  stop_host
  # First, while Loki still accepts the lines it has read.
  docker compose --profile monitoring stop alloy
  # shellcheck disable=SC2086
  exec docker compose --profile monitoring stop $tools
fi
mkdir -p data
if [ -s monitoring/alertmanager/webhook_url ]; then ALERT_ROUTE=webhook; else ALERT_ROUTE=quiet; fi
export ALERT_ROUTE
# Shown with every alert. The project sets it.
if [ -f market-data/.env ]; then
  named=$(sed -n 's/^DEPLOYMENT_ENVIRONMENT=//p' market-data/.env)
fi
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-${named:-local}}"
# What only a project knows how to prepare, such as an account that measures its database.
for prepare in */scripts/prepare-monitoring.sh; do sh "$prepare"; done
# shellcheck disable=SC2086
docker compose --profile monitoring up -d --wait $tools
# Grafana reads dashboards from files, but playlists only through its API: change each, or create it.
for playlist in monitoring/grafana/playlists/*.json */monitoring/playlists/*.json; do
  docker compose exec -T grafana sh -c '
    body=$(cat)
    send() {
      curl -fsS -o /dev/null -X "$1" -u "admin:$GF_SECURITY_ADMIN_PASSWORD" -H "Content-Type: $2" \
        --data-binary "$body" "http://127.0.0.1:3000/apis/playlist.grafana.app/v1/namespaces/default/playlists$3"
    }
    send PATCH application/merge-patch+json "/$1" 2>/dev/null || send POST application/json ""
  ' - "$(basename "$playlist" .json)" < "$playlist" ||
    echo "Grafana did not accept $playlist; the rest of the monitoring works" >&2
done
stop_host
if python3 -c 'import psutil' 2>/dev/null; then
  nohup python3 monitoring/host/host_metrics.py > data/host-metrics.log 2>&1 &
  echo $! > "$pid_file"
else
  echo "The live system page stays empty without psutil. Install it with: python3 -m pip install -r monitoring/host/requirements.txt" >&2
fi
echo "Overview:    http://127.0.0.1:3001"
echo "System, log: http://127.0.0.1:3001/d/market-data-live"
echo "Playlists:   http://127.0.0.1:3001/playlists"
echo "Alerts:      http://127.0.0.1:9091/alerts"
if ! curl -fs --max-time 3 http://127.0.0.1:9090/metrics | grep -q '^service_build_info'; then
  echo "The service is stopped, or an older build that stores no logs. Start the new one with: sh market-data/scripts/dev.sh" >&2
fi
