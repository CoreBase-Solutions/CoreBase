#!/usr/bin/env bash
# CoreBase Enterprise — Private Client Server Installer (Ubuntu / Debian LTS)
# Usage: sudo ./deploy/linux/install.sh [/opt/corebase]
set -euo pipefail

APP_DIR="${1:-/opt/corebase}"
ENV_DIR="/etc/corebase"
APP_ENV_FILE="${ENV_DIR}/app.env"
MIGRATOR_ENV_FILE="${ENV_DIR}/migrator.env"
STORAGE_DIR="/var/lib/corebase/storage"
BACKUP_DIR="/var/backups/corebase"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run this installer with sudo/root." >&2
  exit 1
fi

echo "==> Installing CoreBase into ${APP_DIR}"
id -u corebase >/dev/null 2>&1 || useradd --system --home-dir "${APP_DIR}" --shell /usr/sbin/nologin corebase

mkdir -p "${ENV_DIR}" "${STORAGE_DIR}" "${BACKUP_DIR}"
chown -R corebase:corebase "${STORAGE_DIR}" "${BACKUP_DIR}"

if [[ ! -f "${APP_ENV_FILE}" ]]; then
  SECRET_KEY="$(openssl rand -hex 32)"
  cat > "${APP_ENV_FILE}" <<EOF
# Runtime environment for corebase & corebase-worker (NOBYPASSRLS role only — NO migrator creds!)
COREBASE_ENV=production
COREBASE_COOKIE_SECURE=true
COREBASE_DATABASE_URL=postgresql://corebase_app:CHANGE_APP_DB_PASS@127.0.0.1:5432/corebase
COREBASE_SECRET_KEY=${SECRET_KEY}
COREBASE_LICENSE_PUBLIC_KEY=
COREBASE_LICENSE_TOKEN=
COREBASE_STORAGE_LOCAL_ROOT=${STORAGE_DIR}
COREBASE_WEB_CLIENT_DIR=${APP_DIR}/frontend/dist
EOF
  chmod 600 "${APP_ENV_FILE}"
  chown corebase:corebase "${APP_ENV_FILE}"
  echo "Created ${APP_ENV_FILE} (corebase:corebase, 0600)."
fi

if [[ ! -f "${MIGRATOR_ENV_FILE}" ]]; then
  cat > "${MIGRATOR_ENV_FILE}" <<EOF
# Privileged operator-only credentials (root:root, 0600) — NEVER readable by the corebase service!
COREBASE_DATABASE_MIGRATOR_URL=postgresql://corebase_migrator:CHANGE_MIGRATOR_DB_PASS@127.0.0.1:5432/corebase
EOF
  chmod 600 "${MIGRATOR_ENV_FILE}"
  chown root:root "${MIGRATOR_ENV_FILE}"
  echo "Created ${MIGRATOR_ENV_FILE} (root:root, 0600)."
fi

echo "==> Installing backend Python dependencies"
(cd "${APP_DIR}/backend" && uv sync --no-dev)

echo "==> Building frontend production bundle"
(cd "${APP_DIR}/frontend" && npm ci && npm run build)

echo "==> Installing systemd services"
sed "s|/opt/corebase|${APP_DIR}|g" "${APP_DIR}/deploy/linux/corebase.service" > /etc/systemd/system/corebase.service
sed "s|/opt/corebase|${APP_DIR}|g" "${APP_DIR}/deploy/linux/corebase-worker.service" > /etc/systemd/system/corebase-worker.service
systemctl daemon-reload

echo ""
echo "Next steps to finish client server setup:"
echo "  1. Edit ${APP_ENV_FILE} (app DB password, COREBASE_LICENSE_PUBLIC_KEY, COREBASE_LICENSE_TOKEN)"
echo "     and ${MIGRATOR_ENV_FILE} (migrator DB password — root-only)."
echo "  2. Run DB migrations:   cd ${APP_DIR}/backend && set -a && source ${APP_ENV_FILE} && source ${MIGRATOR_ENV_FILE} && set +a && uv run alembic upgrade head"
echo "  3. Provision client:    uv run python scripts/provision_client.py --slug <slug> --company-name '<Name>' --voen <VOEN> --admin-email <email> --admin-password '<pass>'"
echo "  4. Start services:      sudo systemctl enable --now corebase corebase-worker"
echo "  5. Configure HTTPS via ${APP_DIR}/deploy/linux/nginx.conf + certbot and schedule ${APP_DIR}/deploy/linux/backup.sh."
