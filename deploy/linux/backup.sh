#!/bin/sh
set -eu
umask 077
# Run with app.env + operator.env loaded by the service below. Stop every
# deployment-specific worker as well if asynchronous workers are introduced.
systemctl stop corebase.service
trap 'systemctl start corebase.service' EXIT
cd /opt/corebase/current
/opt/corebase/venv/bin/python -m corebase_application.backup create \
  --output "/var/backups/corebase/$(date -u +%Y%m%dT%H%M%SZ)" \
  --application-stopped
