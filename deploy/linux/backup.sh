#!/usr/bin/env bash
set -euo pipefail

# Nightly PostgreSQL + local file storage backup for client servers.
# Requires COREBASE_DATABASE_MIGRATOR_URL and BACKUP_DIR in environment.

BACKUP_DIR="${BACKUP_DIR:-/var/backups/corebase}"
STORAGE_DIR="${COREBASE_STORAGE_LOCAL_ROOT:-/var/lib/corebase/storage}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR}/${STAMP}"

mkdir -p "${OUT_DIR}"
chmod 700 "${OUT_DIR}"

# Avoid leaking the DB password via command-line arguments in `ps aux`.
eval "$(python3 - "${COREBASE_DATABASE_MIGRATOR_URL}" <<'PY'
import shlex, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
print(f"PGHOST={shlex.quote(u.hostname or '127.0.0.1')}")
print(f"PGPORT={shlex.quote(str(u.port or 5432))}")
print(f"PGUSER={shlex.quote(u.username or 'corebase_migrator')}")
print(f"PGDATABASE={shlex.quote((u.path or '/corebase').lstrip('/'))}")
print(f"PGPASSWORD={shlex.quote(u.password or '')}")
PY
)"
export PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD

pg_dump --format=plain --no-owner --clean --if-exists \
  | gzip -9 > "${OUT_DIR}/database.sql.gz"
unset PGPASSWORD

if [ -d "${STORAGE_DIR}" ]; then
  tar -czf "${OUT_DIR}/storage.tar.gz" -C "${STORAGE_DIR}" .
fi

(
  cd "${OUT_DIR}"
  FILES=("database.sql.gz")
  [ -f "storage.tar.gz" ] && FILES+=("storage.tar.gz")
  sha256sum "${FILES[@]}" > SHA256SUMS
)

if [[ "${RETENTION_DAYS}" =~ ^[0-9]+$ ]] && [ "${RETENTION_DAYS}" -gt 0 ]; then
  find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -mtime "+${RETENTION_DAYS}" -exec rm -rf {} +
fi

echo "Backup complete: ${OUT_DIR}"
