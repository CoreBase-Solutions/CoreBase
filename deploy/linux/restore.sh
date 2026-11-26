#!/usr/bin/env bash
set -euo pipefail

# Restore a CoreBase backup created by backup.sh.
# Usage: ./restore.sh /var/backups/corebase/20261126T020000Z

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_dir>" >&2
  exit 1
fi

IN_DIR="$1"
STORAGE_DIR="${COREBASE_STORAGE_LOCAL_ROOT:-/var/lib/corebase/storage}"

(cd "${IN_DIR}" && sha256sum -c SHA256SUMS)

gunzip -c "${IN_DIR}/database.sql.gz" \
  | psql "${COREBASE_DATABASE_MIGRATOR_URL}" -v ON_ERROR_STOP=1

if [ -f "${IN_DIR}/storage.tar.gz" ]; then
  mkdir -p "${STORAGE_DIR}"
  tar -xzf "${IN_DIR}/storage.tar.gz" -C "${STORAGE_DIR}"
fi

echo "Restore complete from ${IN_DIR}"
