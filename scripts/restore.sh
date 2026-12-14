#!/bin/sh
# Restore a dump made by scripts/backup.sh. This replaces the current data.
# Usage: scripts/restore.sh backups/cdc_claims-YYYYMMDD-HHMMSS.dump
set -eu
cd "$(dirname "$0")/.."
DUMP="${1:?Give the dump file to restore}"
[ -f "$DUMP" ] || { echo "Not found: $DUMP" >&2; exit 1; }
printf 'Replace all data in the database with %s? Type yes: ' "$DUMP"
read -r answer
[ "$answer" = yes ] || { echo 'Cancelled.'; exit 1; }
docker compose stop web
docker compose cp "$DUMP" db:/tmp/restore.dump
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner /tmp/restore.dump'
docker compose exec -T db rm -f /tmp/restore.dump
docker compose start web
echo 'Restore complete.'
