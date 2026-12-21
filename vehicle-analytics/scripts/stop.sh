#!/bin/sh
# Stops a copy started by ../../vehicle-analytics/scripts/dev.sh, so that ports 8100 to 8103 are free.
# Does nothing if none runs. Other programs are never stopped; a port they hold is reported.
set -eu
. "$(dirname "$0")/common.sh"
ports="8100 8101 8102 8103"
holders() {
  for port in $ports; do lsof -t -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null || true; done | sort -u
}
pids=$(holders)
[ -n "$pids" ] || exit 0
for pid in $pids; do
  name=$(ps -o comm= -p "$pid" || true)
  case $name in
    '' | vehicle-analytics | */vehicle-analytics) ;;
    # Docker Desktop holds the ports of a container; that is the deployed copy, handled by compose.
    *com.docker* | *docker* | *vpnkit*) continue ;;
    *)
      echo "A port of 8100 to 8103 is used by another program: $name (process $pid). Stop it first." >&2
      exit 1
      ;;
  esac
  echo "Stopping the development copy (process $pid)..."
  kill "$pid" 2>/dev/null || true
done
waited=0
while [ -n "$(for pid in $pids; do kill -0 "$pid" 2>/dev/null && echo "$pid"; done)" ]; do
  [ "$waited" -lt 15 ] || { echo "It did not stop in 15 s; ending it. Unfinished work is done again later." >&2; kill -9 $pids 2>/dev/null || true; break; }
  sleep 1
  waited=$((waited + 1))
done
