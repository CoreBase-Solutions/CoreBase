#!/usr/bin/env bash
# CoreBase Enterprise — Private Client Server Installer (Ubuntu / Debian LTS)
# Usage: sudo ./deploy/linux/install.sh [/opt/corebase]
set -euo pipefail

APP_DIR="${1:-/opt/corebase}"
ENV_DIR="/etc/corebase"
ENV_FILE="${ENV_DIR}/app.env"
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

if [[ ! -f "${ENV_FILE}" ]]; then
  SECRET_KEY="$(openssl rand -hex 32)"
  cat > "${ENV_FILE}" <<EOF
COREBASE_ENV=production
COREBASE_COOKIE_SECURE=true
COREBASE_DATABASE_URL=postgresql://corebase_app:CHANGE_APP_DB_PASS@127.0.0.1:5432/corebase
COREBASE_DATABASE_MIGRATOR_URL=postgresql://corebase_migrator:CHANGE_MIGRATOR_DB_PASS@127.0.0.1:5432/corebase
COREBASE_SECRET_KEY=${SECRET_KEY}
COREBASE_LICENSE_PUBLIC_KEY=
COREBASE_LICENSE_TOKEN=
COREBASE_STORAGE_LOCAL_ROOT=${STORAGE_DIR}
COREBASE_WEB_CLIENT_DIR=${APP_DIR}/frontend/dist
EOF
  chmod 600 "${ENV_FILE}"
  chown corebase:corebase "${ENV_FILE}"
  echo "Created ${ENV_FILE} with generated random secret (set DB passwords, COREBASE_LICENSE_PUBLIC_KEY, and COREBASE_LICENSE_TOKEN)."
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
echo "  1. Edit ${ENV_FILE} with production PostgreSQL passwords, COREBASE_LICENSE_PUBLIC_KEY, and COREBASE_LICENSE_TOKEN."
echo "  2. Run DB migrations:   cd ${APP_DIR}/backend && set -a && source ${ENV_FILE} && set +a && uv run alembic upgrade head"
echo "  3. Provision client:    uv run python scripts/provision_client.py --slug <slug> --company-name '<Name>' --voen <VOEN> --admin-email <email> --admin-password '<pass>'"
echo "  4. Start services:      sudo systemctl enable --now corebase corebase-worker"
echo "  5. Configure HTTPS via ${APP_DIR}/deploy/linux/nginx.conf + certbot and schedule ${APP_DIR}/deploy/linux/backup.sh."
