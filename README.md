# CoreBase Enterprise (v2)

A lean, modular, Python-first ERP built for **private client server deployments** (Odoo Enterprise style) and tailored for the **Azerbaijani market** (`AZN`, `VÖEN`, `ƏDV 18%`, IFRS-aligned AZ National Chart of Accounts, English + Azerbaijani UI).

Built on **FastAPI + SQLAlchemy 2 + PostgreSQL 16 (forced RLS)** with a **Tabler-styled React 19 + TypeScript** frontend (two-level vertical tabs on the left).

> **Status:** Phases 0–4 complete (Core Foundation, CRM, Sales, Invoicing & Payments, Inventory, Purchase, Double-Entry Accounting, Azerbaijan Localization Pack, Offline Licensing, Outbox Worker, Production Hardening, and Linux Private-Server Deployment). The archived v1 codebase remains read-only in git history at commit `a2eec8f`.

## Start Here

- **Architecture & Roadmap:** [docs/PLAN.md](docs/PLAN.md)
- **Private-Server Linux Deployment & Backups:** [deploy/linux/README.md](deploy/linux/README.md)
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

## Issuing a Client Server License

```bash
cd backend
COREBASE_LICENSE_SECRET="<your-signing-secret>" uv run python scripts/issue_license.py \
  --client "Baku Industrial LLC" \
  --modules crm,sales,invoicing,inventory,purchase,accounting \
  --max-users 25 \
  --days 365
```

Place the generated token in the client server's `COREBASE_LICENSE_TOKEN` environment variable.

## Verification Commands

```bash
# Backend (lint, format, strict typing, real PostgreSQL 16 tests + pg_dump/psql restore drill)
cd backend
uv run ruff check src tests migrations scripts
uv run ruff format --check src tests migrations scripts
uv run mypy
uv run pytest

# Frontend (regenerate OpenAPI types, typecheck, production build)
cd backend && uv run python scripts/export_openapi.py
cd ../frontend && npm run api:gen && npm run build
```

## Optional Docker PostgreSQL

```bash
cp .env.example .env
docker compose up -d postgres
```
