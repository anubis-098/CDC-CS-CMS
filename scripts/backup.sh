#!/bin/sh
# Back up the PostgreSQL database to backups/ and keep the newest dumps.
# Usage: scripts/backup.sh [days-to-keep]   (default 14; run from any folder)
set -eu
cd "$(dirname "$0")/.."
KEEP_DAYS="${1:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
FILE="cdc_claims-$STAMP.dump"
mkdir -p backups
# Dump inside the container and copy the file out, so no shell touches the binary stream.
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/backup.dump'
docker compose cp db:/tmp/backup.dump "backups/$FILE"
docker compose exec -T db rm -f /tmp/backup.dump
find backups -name 'cdc_claims-*.dump' -type f -mtime +"$KEEP_DAYS" -delete
echo "Saved backups/$FILE"
