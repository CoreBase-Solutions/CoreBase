#!/usr/bin/env bash
set -euo pipefail

# Restore a CoreBase backup created by backup.sh (supports plain -Fc, .age, and .gpg).
# Usage: sudo ./restore.sh /var/backups/corebase/20261221T020000Z

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_dir>" >&2
  exit 1
fi

IN_DIR="$1"
STORAGE_DIR="${COREBASE_STORAGE_LOCAL_ROOT:-/var/lib/corebase/storage}"

(cd "${IN_DIR}" && sha256sum -c SHA256SUMS)

WORK_TMP="$(mktemp -d)"
PGPASS_TMP="${WORK_TMP}/.pgpass"
chmod 700 "${WORK_TMP}"
trap 'rm -rf "${WORK_TMP}"' EXIT

eval "$(python3 - "${COREBASE_DATABASE_MIGRATOR_URL}" "${PGPASS_TMP}" <<'PY'
import shlex, sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
host = u.hostname or "127.0.0.1"
port = str(u.port or 5432)
user = u.username or "corebase_migrator"
db = (u.path or "/corebase").lstrip("/")
pw = (u.password or "").replace("\\", "\\\\").replace(":", "\\:")
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    fh.write(f"{host}:{port}:{db}:{user}:{pw}\n")
print(f"PGHOST={shlex.quote(host)}")
print(f"PGPORT={shlex.quote(port)}")
print(f"PGUSER={shlex.quote(user)}")
print(f"PGDATABASE={shlex.quote(db)}")
PY
)"
chmod 600 "${PGPASS_TMP}"
export PGHOST PGPORT PGUSER PGDATABASE PGPASSFILE="${PGPASS_TMP}"

STOPPED_SERVICES=0
if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet corebase; then
  systemctl stop corebase corebase-worker || true
  STOPPED_SERVICES=1
fi

decrypt_if_needed() {
  local base="$1"
  local out="$2"
  if [ -f "${IN_DIR}/${base}" ]; then
    cp "${IN_DIR}/${base}" "${out}"
  elif [ -f "${IN_DIR}/${base}.age" ]; then
    age --decrypt -i "${BACKUP_AGE_IDENTITY:?Set BACKUP_AGE_IDENTITY}" -o "${out}" "${IN_DIR}/${base}.age"
  elif [ -f "${IN_DIR}/${base}.gpg" ]; then
    gpg --batch --yes --decrypt --output "${out}" "${IN_DIR}/${base}.gpg"
  else
    return 1
  fi
}

if decrypt_if_needed "database.dump" "${WORK_TMP}/database.dump"; then
  pg_restore --clean --if-exists --no-owner --dbname="${PGDATABASE}" "${WORK_TMP}/database.dump"
elif [ -f "${IN_DIR}/database.sql.gz" ]; then
  gunzip -c "${IN_DIR}/database.sql.gz" | psql -v ON_ERROR_STOP=1
else
  echo "No recognized database dump found in ${IN_DIR}" >&2
  exit 1
fi

if decrypt_if_needed "storage.tar.gz" "${WORK_TMP}/storage.tar.gz"; then
  mkdir -p "${STORAGE_DIR}"
  tar -xzf "${WORK_TMP}/storage.tar.gz" -C "${STORAGE_DIR}"
  if id -u corebase >/dev/null 2>&1; then
    chown -R corebase:corebase "${STORAGE_DIR}"
  fi
fi

if [ "${STOPPED_SERVICES}" -eq 1 ]; then
  systemctl start corebase corebase-worker
fi

echo "Restore complete from ${IN_DIR}"
