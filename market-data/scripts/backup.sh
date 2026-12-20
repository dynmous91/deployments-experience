#!/bin/sh
# Saves the price history to backups/, and proves that a saved copy can be restored.
#
#   sh market-data/scripts/backup.sh                 save it; the service keeps running
#   sh market-data/scripts/backup.sh restore-test    restore the newest copy to an empty, temporary database
#                                        and compare it with what was saved
#
# Daily copies are kept for 35 days, and the first of each month for a year. They are on this
# machine and not encrypted: docs/OPERATIONS.md#backup-and-restore says what production needs.
set -eu
umask 077
cd "$(dirname "$0")/.."
# The service that is deployed, and the description of everything that runs.
APP_DIR=$(cd "${APP_DIR:-../../market-data}" && pwd)
export APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$PWD/../compose.yaml}"
daily=backups/daily
monthly=backups/monthly
began=$(date +%s)
query="psql -qAt -v ON_ERROR_STOP=1 -U market_admin -d market"

# Read by the monitoring. Replaced as a whole, so that it is never read half-written.
publish() {
  mkdir -p data/metrics
  cat > "data/metrics/$1.tmp"
  chmod 644 "data/metrics/$1.tmp"
  mv "data/metrics/$1.tmp" "data/metrics/$1.prom"
}

if [ "${1:-}" = restore-test ]; then
  copy=$(find "$daily" -name 'market-*.dump' 2>/dev/null | sort | tail -n 1)
  [ -n "$copy" ] || { echo "There is no backup yet. Make one with: sh market-data/scripts/backup.sh" >&2; exit 1; }
  echo "Restoring $copy to a temporary database..."
  temporary=$(docker run -d --rm -e POSTGRES_USER=market_admin -e POSTGRES_PASSWORD=temporary -e POSTGRES_DB=market \
    -v "$PWD/db/local-accounts.sql:/docker-entrypoint-initdb.d/local-accounts.sql:ro" \
    "$(docker compose config --images postgres)")
  trap 'docker rm -fv "$temporary" >/dev/null 2>&1; rm -f "$copy.restored"' EXIT
  waited=0
  # Over the network, because the socket already answers while the database is being prepared.
  until docker exec "$temporary" pg_isready -q -h 127.0.0.1 -U market_admin -d market; do
    waited=$((waited + 1))
    [ "$waited" -lt 60 ] || { echo "The temporary database did not start." >&2; exit 1; }
    sleep 1
  done
  docker exec -i "$temporary" pg_restore --exit-on-error -U market_admin -d market < "$copy"
  # shellcheck disable=SC2086
  docker exec -i "$temporary" $query < db/fingerprint.sql > "$copy.restored"
  diff "${copy%.dump}.fingerprint" "$copy.restored" || { echo "The restored copy differs from what was saved." >&2; exit 1; }
  now=$(date +%s)
  publish restore <<METRICS
# HELP restore_test_last_success_timestamp_seconds When a backup was last restored and found equal.
# TYPE restore_test_last_success_timestamp_seconds gauge
restore_test_last_success_timestamp_seconds $now
# HELP restore_test_duration_seconds How long that took.
# TYPE restore_test_duration_seconds gauge
restore_test_duration_seconds $((now - began))
METRICS
  echo "The restored copy equals what was saved. It took $((now - began)) s."
  exit 0
fi

mkdir -p "$daily" "$monthly"
name=$daily/market-$(date -u +%Y%m%dT%H%M%SZ)
trap 'rm -f "$name.part" "$name.fingerprint.part"; docker compose exec -T postgres rm -f /tmp/market.dump' EXIT
# The copy and its fingerprint describe the same moment, although recording continues.
{
  cat <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT pg_export_snapshot() AS snapshot \gset
\setenv SNAPSHOT :snapshot
\! pg_dump -U market_admin -d market -Fc --snapshot="$SNAPSHOT" -f /tmp/market.dump || rm -f /tmp/market.dump
SQL
  cat db/fingerprint.sql
  echo 'COMMIT;'
} | docker compose exec -T postgres $query > "$name.fingerprint.part"
docker compose exec -T postgres cat /tmp/market.dump > "$name.part"
docker compose exec -T postgres pg_restore --list /tmp/market.dump >/dev/null
[ -s "$name.part" ]
mv "$name.fingerprint.part" "$name.fingerprint"
mv "$name.part" "$name.dump"

first=$monthly/market-$(date -u +%Y%m)
if [ ! -e "$first.dump" ]; then
  cp "$name.dump" "$first.dump"
  cp "$name.fingerprint" "$first.fingerprint"
fi
find "$daily" -name 'market-*' -mtime +35 -delete
find "$monthly" -name 'market-*' -mtime +366 -delete

now=$(date +%s)
size=$(wc -c < "$name.dump" | tr -d ' ')
publish backup <<METRICS
# HELP backup_last_success_timestamp_seconds When the price history was last saved.
# TYPE backup_last_success_timestamp_seconds gauge
backup_last_success_timestamp_seconds $now
# HELP backup_size_bytes Size of that copy.
# TYPE backup_size_bytes gauge
backup_size_bytes $size
# HELP backup_duration_seconds How long saving it took.
# TYPE backup_duration_seconds gauge
backup_duration_seconds $((now - began))
METRICS
echo "Saved $name.dump ($size bytes)."
