#!/bin/sh
# Saves the database (plans, lists, review decisions, catalog) and proves the copy can be restored.
#   sh ai-food-creative/scripts/backup.sh          save a copy in backups/, keep 14
#   sh ai-food-creative/scripts/backup.sh test     restore the newest copy into a scratch database and compare
# Results go to data/metrics/backup.prom, which node-exporter passes to Prometheus.
set -eu
. "$(dirname "$0")/common.sh"
mkdir -p backups
psql() { docker compose exec -T food-postgres psql -qAt -U postgres "$@"; }
counts() {
  psql -d "$1" -c "SELECT string_agg(t || '=' || n, ' ' ORDER BY t) FROM (
    SELECT 'plans' t, count(*) n FROM mealplan.planned_meal UNION ALL SELECT 'lists', count(*) FROM mealplan.grocery_list
    UNION ALL SELECT 'items', count(*) FROM mealplan.grocery_item UNION ALL SELECT 'decisions', count(*) FROM mealplan.line_decision
    UNION ALL SELECT 'recipes', count(*) FROM mealplan.recipe) c"
}
write_metric() {
  tmp=data/metrics/.backup.$$
  { [ ! -f data/metrics/backup.prom ] || grep -v "^$1 " data/metrics/backup.prom || true; echo "$1 $2"; } > "$tmp"
  mv "$tmp" data/metrics/backup.prom
}
docker compose up -d --wait food-postgres
if [ "${1:-}" = test ]; then
  newest=$(ls -1t backups/*.dump 2>/dev/null | head -1)
  [ -n "$newest" ] || { echo "No backup yet. Run backup.sh first." >&2; exit 1; }
  began=$(date +%s)
  psql -d postgres -c "DROP DATABASE IF EXISTS restore_test" -c "CREATE DATABASE restore_test"
  docker compose exec -T food-postgres pg_restore -U postgres -d restore_test --no-owner < "$newest"
  expected=$(cat "${newest%.dump}.counts")
  found=$(counts restore_test)
  psql -d postgres -c "DROP DATABASE restore_test"
  [ "$expected" = "$found" ] || { echo "Restored copy differs: expected $expected, found $found" >&2; exit 1; }
  write_metric food_restore_test_last_success_timestamp_seconds "$(date +%s)"
  echo "Restored $newest and compared in $(( $(date +%s) - began )) s: $found"
  exit 0
fi
name=backups/mealplan-$(date -u +%Y%m%dT%H%M%SZ)
docker compose exec -T food-postgres pg_dump -U postgres -d mealplan -Fc > "$name.dump"
counts mealplan > "$name.counts"
ls -1t backups/*.dump | tail -n +15 | while read -r old; do rm -f "$old" "${old%.dump}.counts"; done
write_metric food_backup_last_success_timestamp_seconds "$(date +%s)"
write_metric food_backup_last_size_bytes "$(wc -c < "$name.dump" | tr -d ' ')"
echo "Saved $name.dump ($(du -h "$name.dump" | cut -f1))"
