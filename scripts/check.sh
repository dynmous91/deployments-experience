#!/bin/sh
# Checks everything in this repository that can be checked without starting or changing anything:
# scripts, container settings, the connection of each project to the monitoring, alert rules and their
# tests, log settings, dashboards, documentation.
# GitHub runs the same on every change. Needs Docker, jq and Python 3.
#
#   sh scripts/check.sh
set -eu
cd "$(dirname "$0")/.."
step() { echo "== $1"; }

step "Scripts"
for script in scripts/*.sh */scripts/*.sh; do sh -n "$script"; done
for program in monitoring/host/host_metrics.py scripts/check-docs.py; do
  python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$program"
done

step "Containers"
settings=$(docker compose --profile app --profile monitoring config --format json)
# The tools below are those that run, in the same versions.
image() { printf '%s' "$settings" | jq -r ".services[\"$1\"].image"; }

# A project is a folder with a compose.yaml. What it brings is used only if the shared settings name
# it, and forgetting that fails silently: an alert that never fires, a dashboard that never appears.
step "Projects"
missing=0
need() { "$@" >/dev/null || { echo "$project: $what" >&2; missing=1; }; }
mounted() { printf '%s' "$settings" | jq -e --arg from "/$project/monitoring$2" ".services[\"$1\"].volumes | any(.source | endswith(\$from))"; }
for file in */compose.yaml; do
  project=${file%/compose.yaml}
  what="not under \"include\" in compose.yaml"; need grep -qxF "  - $file" compose.yaml
  for part in alerts.yml targets.yml; do
    [ -f "$project/monitoring/$part" ] || continue
    what="$part is not named in monitoring/prometheus/prometheus.yml"
    need grep -qxF "  - /etc/projects/$project/$part" monitoring/prometheus/prometheus.yml
    what="its folder monitoring is not mounted in prometheus"; need mounted prometheus ""
  done
  if [ -d "$project/monitoring/dashboards" ]; then what="its dashboards are not mounted in grafana"; need mounted grafana /dashboards; fi
  if [ -f "$project/monitoring/logs.alloy" ]; then what="logs.alloy is not mounted in alloy"; need mounted alloy /logs.alloy; fi
  echo "$project"
done
[ "$missing" = 0 ]

step "Measurements and alerts"
set --
for folder in */monitoring/; do
  set -- "$@" -v "$PWD/${folder%/}:/etc/projects/${folder%/monitoring/}:ro"
done
docker run --rm -v "$PWD/monitoring/prometheus:/p:ro" "$@" --entrypoint sh "$(image prometheus)" -ec '
  promtool check config /p/prometheus.yml
  promtool test rules /p/alerts.test.yml /etc/projects/*/alerts.test.yml'

step "Log storage and alert sending"
docker run --rm -v "$PWD/monitoring/loki:/c:ro" "$(image loki)" -config.file=/c/loki.yml -verify-config
docker run --rm -v "$PWD/monitoring/alloy:/c:ro" "$(image alloy)" fmt --test /c/config.alloy
for logs in */monitoring/logs.alloy; do
  docker run --rm -v "$PWD/${logs%/logs.alloy}:/c:ro" "$(image alloy)" fmt --test /c/logs.alloy
done
docker run --rm -v "$PWD/monitoring/alertmanager:/c:ro" --entrypoint amtool "$(image alertmanager)" \
  check-config /c/quiet.yml /c/webhook.yml

step "Dashboards and playlists"
for dashboard in monitoring/grafana/dashboards/*.json */monitoring/dashboards/*.json; do
  jq -e '.uid and (.panels | length > 0)' "$dashboard" >/dev/null || { echo "$dashboard has no uid or panels" >&2; exit 1; }
done
for playlist in monitoring/grafana/playlists/*.json */monitoring/playlists/*.json; do
  jq -e '.spec.items | length > 0' "$playlist" >/dev/null || { echo "$playlist is empty" >&2; exit 1; }
done

step "Documentation"
python3 scripts/check-docs.py

echo "Everything passed."
