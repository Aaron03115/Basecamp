#!/usr/bin/env bash
# Save a compressed copy of the Basecamp database. Run ON THE SERVER:
#
#   bash /opt/basecamp/deploy/backup-db.sh            # writes to ~/basecamp-backups/
#   BACKUP_DIR=/some/dir DB_NAME=basecamp bash deploy/backup-db.sh
#
# Keeps the 14 newest backups. Restore with:
#   gunzip -c ~/basecamp-backups/<file>.sql.gz | sudo -u postgres psql basecamp
set -euo pipefail

DB_NAME="${DB_NAME:-basecamp}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/basecamp-backups}"
mkdir -p "$BACKUP_DIR"
OUT="${BACKUP_DIR}/${DB_NAME}-$(date +%Y-%m-%d-%H%M%S).sql.gz"

if [ "$(id -u)" -eq 0 ]; then
  runuser -u postgres -- pg_dump --clean --if-exists "$DB_NAME" | gzip > "$OUT"
else
  sudo -u postgres pg_dump --clean --if-exists "$DB_NAME" | gzip > "$OUT"
fi
echo "Backup written: $OUT ($(du -h "$OUT" | cut -f1))"

# Delete all but the 14 newest backups of this database.
ls -1t "${BACKUP_DIR}/${DB_NAME}-"*.sql.gz 2>/dev/null | tail -n +15 | xargs -r rm -f --
