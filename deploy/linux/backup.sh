#!/usr/bin/env bash
set -euo pipefail

# Nightly PostgreSQL + local file storage backup for client servers.
# Requires COREBASE_DATABASE_MIGRATOR_URL and BACKUP_DIR in environment.

BACKUP_DIR="${BACKUP_DIR:-/var/backups/corebase}"
STORAGE_DIR="${COREBASE_STORAGE_LOCAL_ROOT:-/var/lib/corebase/storage}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR}/${STAMP}"

mkdir -p "${OUT_DIR}"
chmod 700 "${OUT_DIR}"

pg_dump "${COREBASE_DATABASE_MIGRATOR_URL}" --format=plain --no-owner --clean --if-exists \
  | gzip -9 > "${OUT_DIR}/database.sql.gz"

if [ -d "${STORAGE_DIR}" ]; then
  tar -czf "${OUT_DIR}/storage.tar.gz" -C "${STORAGE_DIR}" .
fi

sha256sum "${OUT_DIR}"/* > "${OUT_DIR}/SHA256SUMS"
echo "Backup complete: ${OUT_DIR}"
