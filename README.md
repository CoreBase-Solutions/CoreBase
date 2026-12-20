# CoreBase Enterprise (v2)

A lean, modular, Python-first ERP built for **private client server deployments** (Odoo Enterprise style) and tailored for **Azerbaijani micro & small businesses** (`AZN`, `VÖEN`, `Sadələşdirilmiş Vergi 2%`, `ƏDV 18%`, `E-qaimə №`, `Təhvil-Təslim Aktı`, IFRS-aligned AZ National Chart of Accounts, English + Azerbaijani UI).

Built on **FastAPI + SQLAlchemy 2 + PostgreSQL 16 (forced RLS)** with a **Tabler-styled React 19 + TypeScript** frontend (two-level vertical tabs on the left).

> **Status:** Phases 0–6 complete — Core Foundation, CRM, Sales (with printable `Qiymət Təklifi` & `Təhvil-Təslim Aktı`), Invoicing (with `Qaimə-Faktura`, `E-qaimə №`, Payments, Aging, Credit Notes & AZ Bank CSV matching), Inventory, Purchase, Double-Entry Accounting (Trial Balance, Profit & Loss, Balance Sheet, Output/Input `ƏDV 18%`, `Sadələşdirilmiş 2%`, CBAR FX rates), Forced-RLS Attachments, CSV/Excel Bulk Imports, Styled `.xlsx` Exports, Offline Licensing, Outbox Worker, Production Config Guards, and Native Linux Private-Server Deployment. Archived v1 remains read-only in git history at `a2eec8f`.

## Start Here

- **Architecture & Roadmap:** [docs/PLAN.md](docs/PLAN.md)
- **Private-Server Linux Deployment & Installer:** [deploy/linux/README.md](deploy/linux/README.md) · [deploy/linux/install.sh](deploy/linux/install.sh)
- **Azerbaijan Localization Regulatory Sources:** [docs/localization/az/SOURCES.md](docs/localization/az/SOURCES.md)
- **AI Agent & Contributor Rules (Required Reading):** [AGENTS.md](AGENTS.md)

## Quick Start (Zero Docker Needed)

```bash
# 1. Backend dependencies (includes embedded PostgreSQL 16 for local dev & tests)
cd backend
uv sync --group dev

# 2. Frontend dependencies & production build
cd ../frontend
npm install
npm run build

# 3. Boot local dev server (auto-starts PostgreSQL 16, runs migrations, seeds demo tenant)
cd ../backend
uv run python scripts/dev_server.py
```

Open `http://127.0.0.1:8000` and sign in with `admin@corebase.local` / `Admin1234!` (or `reviewer@corebase.local` / `Reviewer1234!` to test four-eyes approvals and journal posting; API docs at `/docs`).
For live frontend HMR during UI work, run `npm run dev` in `frontend/` and open `http://127.0.0.1:5173`.

## Client Private-Server Licensing & Bootstrap

```bash
cd backend
# 1. Generate an offline Ed25519 operator keypair (keep private key offline!)
uv run python scripts/issue_license.py --generate-keypair

# 2. Issue an Ed25519-signed client license token
COREBASE_LICENSE_PRIVATE_KEY="<private-b64>" uv run python scripts/issue_license.py \
  --customer "Baku Micro Trade MMC" \
  --modules crm,sales,invoicing,inventory,purchase,accounting,education \
  --max-users 15 \
  --expires 2027-12-31

# 3. Provision a clean client workspace (no demo data)
uv run python scripts/provision_client.py \
  --slug baku-micro \
  --company-name "Baku Micro Trade MMC" \
  --voen 1401234561 \
  --tax-regime simplified \
  --admin-email director@bakumicro.az \
  --admin-password "<strong-password>"
```

## Verification Commands

```bash
# Backend (lint, format, strict typing, 32 real PostgreSQL 16 tests + pg_dump/psql restore drill)
cd backend
uv run ruff check src tests migrations scripts
uv run ruff format --check src tests migrations scripts
uv run mypy
uv run pytest

# Frontend (regenerate OpenAPI types, typecheck, code-split production build)
cd backend && uv run python scripts/export_openapi.py
cd ../frontend && npm run api:gen && npm run build
```

## Optional Docker PostgreSQL

```bash
cp .env.example .env
docker compose up -d postgres
```
