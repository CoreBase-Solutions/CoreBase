#!/usr/bin/env bash
set -euo pipefail

# Nightly PostgreSQL (custom format -Fc) + local storage backup with optional age/gpg encryption.
# Source /etc/corebase/migrator.env before running (root-only).

BACKUP_DIR="${BACKUP_DIR:-/var/backups/corebase}"
STORAGE_DIR="${COREBASE_STORAGE_LOCAL_ROOT:-/var/lib/corebase/storage}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR}/${STAMP}"

mkdir -p "${OUT_DIR}"
chmod 700 "${OUT_DIR}"

# Write ephemeral PGPASSFILE (0600) so credentials never appear in `ps aux` or env dumps.
PGPASS_TMP="$(mktemp)"
chmod 600 "${PGPASS_TMP}"
trap 'rm -f "${PGPASS_TMP}"' EXIT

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
export PGHOST PGPORT PGUSER PGDATABASE PGPASSFILE="${PGPASS_TMP}"

DB_DUMP="${OUT_DIR}/database.dump"
pg_dump --format=custom --compress=9 --no-owner -f "${DB_DUMP}"

if [ -d "${STORAGE_DIR}" ]; then
  tar -czf "${OUT_DIR}/storage.tar.gz" -C "${STORAGE_DIR}" .
fi

# Optional at-rest encryption via age (BACKUP_AGE_RECIPIENT) or gpg (BACKUP_GPG_RECIPIENT)
encrypt_file() {
  local src="$1"
  if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
    age -r "${BACKUP_AGE_RECIPIENT}" -o "${src}.age" "${src}"
    rm -f "${src}"
  elif [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
    gpg --batch --yes --encrypt --recipient "${BACKUP_GPG_RECIPIENT}" --output "${src}.gpg" "${src}"
    rm -f "${src}"
  fi
}

encrypt_file "${DB_DUMP}"
[ -f "${OUT_DIR}/storage.tar.gz" ] && encrypt_file "${OUT_DIR}/storage.tar.gz"

(
  cd "${OUT_DIR}"
  FILES=()
  for f in database.dump database.dump.age database.dump.gpg storage.tar.gz storage.tar.gz.age storage.tar.gz.gpg; do
    [ -f "$f" ] && FILES+=("$f")
  done
  sha256sum "${FILES[@]}" > SHA256SUMS
)

if [[ "${RETENTION_DAYS}" =~ ^[0-9]+$ ]] && [ "${RETENTION_DAYS}" -gt 0 ]; then
  find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -mtime "+${RETENTION_DAYS}" -exec rm -rf {} +
fi

echo "Backup complete: ${OUT_DIR}"
