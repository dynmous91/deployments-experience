#!/bin/sh
# Saves the database of vehicle analytics and its day files to backups/, and proves that a saved
# copy can be restored.
#
#   sh vehicle-analytics/scripts/backup.sh                 save; the service keeps running
#   sh vehicle-analytics/scripts/backup.sh restore-test    restore the newest database copy to an empty,
#                                                         temporary database and compare it with what was saved
#
# Daily copies are kept 14 days (docs/DESIGN.md of the service). They are on this machine and not
# encrypted: docs/OPERATIONS.md#backup-and-restore says what production needs.
set -eu
umask 077
. "$(dirname "$0")/common.sh"
daily=backups/daily
began=$(date +%s)
query="psql -qAt -v ON_ERROR_STOP=1 -U postgres -d vehicle_analytics"
say() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*"; }

# Read by node-exporter. Replaced as a whole, so that it is never read half-written.
publish() {
  (umask 022 && mkdir -p data/metrics)
  cat > "data/metrics/$1.tmp"
  chmod 644 "data/metrics/$1.tmp"
  mv "data/metrics/$1.tmp" "data/metrics/$1.prom"
}

if [ "${1:-}" = restore-test ]; then
  copy=$(find "$daily" -name 'vehicle-*.dump' 2>/dev/null | sort | tail -n 1)
  [ -n "$copy" ] || { echo "There is no backup yet. Make one with: sh vehicle-analytics/scripts/backup.sh" >&2; exit 1; }
  say "Restoring $copy to a temporary database"
  temporary=$(docker run -d --rm -e POSTGRES_PASSWORD=temporary -e POSTGRES_DB=vehicle_analytics \
    -v "$PWD/db/local-accounts.sql:/docker-entrypoint-initdb.d/local-accounts.sql:ro" \
    "$(docker compose config --images vehicle-postgres)")
  trap 'docker rm -fv "$temporary" >/dev/null 2>&1; rm -f "$copy.restored"' EXIT
  waited=0
  until docker exec "$temporary" pg_isready -q -h 127.0.0.1 -U postgres -d vehicle_analytics; do
    waited=$((waited + 1))
    [ "$waited" -lt 60 ] || { echo "The temporary database did not start." >&2; exit 1; }
    sleep 1
  done
  docker exec -i "$temporary" pg_restore --exit-on-error -U postgres -d vehicle_analytics < "$copy"
  # shellcheck disable=SC2086
  docker exec -i "$temporary" $query < db/fingerprint.sql > "$copy.restored"
  diff "${copy%.dump}.fingerprint" "$copy.restored" || { echo "The restored copy differs from what was saved." >&2; exit 1; }
  now=$(date +%s)
  publish restore <<METRICS
# HELP vehicle_restore_test_last_success_timestamp_seconds When a backup of vehicle analytics was last restored and found equal.
# TYPE vehicle_restore_test_last_success_timestamp_seconds gauge
vehicle_restore_test_last_success_timestamp_seconds{service="vehicle-analytics"} $now
# HELP vehicle_restore_test_duration_seconds How long that took; the design allows 1 hour.
# TYPE vehicle_restore_test_duration_seconds gauge
vehicle_restore_test_duration_seconds{service="vehicle-analytics"} $((now - began))
METRICS
  say "The restored copy equals what was saved. It took $((now - began)) s."
  exit 0
fi

mkdir -p "$daily"
name=$daily/vehicle-$(date -u +%Y%m%dT%H%M%SZ)
trap 'rm -f "$name.part" "$name.fingerprint.part" "$name.days.part"; docker compose exec -T vehicle-postgres rm -f /tmp/vehicle.dump' EXIT
say "Saving the database"
# The copy and its fingerprint describe the same moment, although data keeps arriving.
{
  cat <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snapshot \gset
\setenv SNAPSHOT :snapshot
\! pg_dump -U postgres -d vehicle_analytics -Fc --snapshot="$SNAPSHOT" -f /tmp/vehicle.dump || rm -f /tmp/vehicle.dump
SQL
  cat db/fingerprint.sql
  echo 'COMMIT;'
} | docker compose exec -T vehicle-postgres $query > "$name.fingerprint.part"
docker compose exec -T vehicle-postgres cat /tmp/vehicle.dump > "$name.part"
docker compose exec -T vehicle-postgres pg_restore --list /tmp/vehicle.dump >/dev/null
[ -s "$name.part" ]
# Day files: finished days of readings, needed to calculate trips again. Read from the data volume
# through a short-lived container, as the service's user.
say "Saving the day files"
volume=$(docker compose --profile app config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["volumes"]["vehicle-data"]["name"])')
docker run --rm -v "$volume:/data:ro" "$(docker compose config --images vehicle-postgres)" \
  sh -c 'cd /data && if [ -d readings ]; then tar -czf - readings; else tar -czf - --files-from /dev/null; fi' > "$name.days.part"
mv "$name.fingerprint.part" "$name.fingerprint"
mv "$name.days.part" "$name.days.tar.gz"
mv "$name.part" "$name.dump"
find "$daily" -name 'vehicle-*' -mtime +14 -delete

now=$(date +%s)
size=$(($(wc -c < "$name.dump") + $(wc -c < "$name.days.tar.gz")))
publish backup <<METRICS
# HELP vehicle_backup_last_success_timestamp_seconds When vehicle analytics was last saved.
# TYPE vehicle_backup_last_success_timestamp_seconds gauge
vehicle_backup_last_success_timestamp_seconds{service="vehicle-analytics"} $now
# HELP vehicle_backup_size_bytes Size of that copy: database and day files.
# TYPE vehicle_backup_size_bytes gauge
vehicle_backup_size_bytes{service="vehicle-analytics"} $size
# HELP vehicle_backup_duration_seconds How long saving it took.
# TYPE vehicle_backup_duration_seconds gauge
vehicle_backup_duration_seconds{service="vehicle-analytics"} $((now - began))
METRICS
say "Saved $name.dump and $name.days.tar.gz ($size bytes)."
