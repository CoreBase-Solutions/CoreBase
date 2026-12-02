# CoreBase — Client Private Server Deployment Guide (Ubuntu / Debian)

CoreBase deploys directly onto a client's private Linux server (no Docker or Kubernetes required).

## 1. Prerequisites
- Ubuntu 22.04 / 24.04 / 26.04 LTS
- PostgreSQL 16+ (`apt install postgresql`)
- Python 3.12+ & `uv`, Nginx, Certbot (for HTTPS)

## 2. Database Bootstrap
```bash
sudo -u postgres createdb corebase
sudo -u postgres psql -d corebase -v ON_ERROR_STOP=1 -f docker/postgres/init/01-roles.sql
# Replace dev passwords immediately in production!
```

## 3. Install & Build
```bash
cd /opt/corebase/backend && uv sync --no-dev
cd /opt/corebase/frontend && npm ci && npm run build
cd /opt/corebase/backend && uv run alembic upgrade head
```

## 4. Issue Signed Client License
Generate a signed offline license token for this client server and place it in `/etc/corebase/app.env` as `COREBASE_LICENSE_TOKEN=...`:
```bash
uv run python scripts/issue_license.py \
  --customer "Client Legal Name MMC" \
  --modules crm,sales,invoicing,inventory,purchase,accounting \
  --max-users 25 \
  --expires 2027-12-31
```

## 5. Bootstrap Client Workspace (Clean Production Setup)
Initialize the client's real legal entity, VÖEN, bank requisites, first admin user, initial fiscal year, and AZ Chart of Accounts (no fake demo data):
```bash
cd /opt/corebase/backend
uv run python scripts/provision_client.py \
  --slug baku-micro \
  --company-name "Baku Micro Trade MMC" \
  --voen 1401234561 \
  --tax-regime simplified \
  --bank-name "Kapital Bank ASC" \
  --iban AZ21AIIB38010019441234567890 \
  --admin-email director@bakumicro.az \
  --admin-name "Director" \
  --admin-password "<initial-strong-password>"
```

## 6. Enable Services & Backups
```bash
sudo cp deploy/linux/corebase.service deploy/linux/corebase-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now corebase corebase-worker
```
Configure `deploy/linux/nginx.conf` for HTTPS and schedule `deploy/linux/backup.sh` nightly via cron or systemd timer.
