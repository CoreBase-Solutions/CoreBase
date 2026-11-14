# Omar's mission and handoff

Owner: `@OmarAlizada`. You own HR → Appointments → Documents → Expenses, end-to-end, plus CRM/Helpdesk/Projects maintenance. Shaeeg + Codex own Sales/Purchase/Inventory/Accounting. Read [the plan](PLAN.md) and [contributing guide](../../CONTRIBUTING.md).

## First mission: HR directory and leave

Once the common baseline is merged, clone/pull main, create `feature/omar/hr-directory`, and inspect the existing Foundation, module manifest and Projects implementation as reference. HR currently has a design preview; do not present it as a working backend.

- [ ] Define the first slice in `docs/modules/hr/README.md` and a GitHub issue.
- [ ] Create independent `packages/python/corebase_hr/` with a manifest, exact permissions, services, schemas, HTTP adapter and tests.
- [ ] Add HR UI under `apps/web/src/features/hr/`; reuse shared UI components and simple patterns.
- [ ] Implement employee records/status, department/team and start date; link a shared person where appropriate.
- [ ] Implement leave request/approve/reject/cancel with date/overlap rules, audit history and explicit approver permission.
- [ ] Keep payroll, tax, medical data, identity-document collection and automated hiring out of this initial slice.
- [ ] Coordinate the migration head and small composition/bootstrap/navigation changes with Shaeeg in the PR.
- [ ] Add standalone/tenant/permission/lifecycle tests and demonstrate keyboard/mobile behavior.
- [ ] Open a draft PR early; request Shaeeg's review; merge a usable slice before expanding scope.

## Following modules

Appointments: booking/rescheduling/cancellation and time-zone/overlap rules, without external calendar dependency.

Documents: safe storage, download, metadata/archive and permissions, without required OCR/editor/signature services.

Expenses: submit/approve/reject/reimbursement tracking and exact money; optional Accounting/Documents connections later.

Each module follows the full definition of done before being called ready for sale. Do not start all four at once.

## Suggested prompt for your coding assistant

> Work on OmarAlizada's assigned HR module in CoreBase. First read AGENTS.md, CONTRIBUTING.md, docs/team/PLAN.md and docs/team/OMAR.md. Confirm the shared baseline is on main, then work on feature/omar/hr-directory in my own checkout. Implement a small independent employee-directory and leave-request module, including backend, module-local frontend, permissions, real PostgreSQL tests and documentation. Reuse Foundation and existing UI patterns. Coordinate shared composition/permissions/navigation and migration changes in the PR; do not edit Shaeeg's Sales/Purchase/Inventory/Accounting code. No payroll or extra infrastructure. Do not mark previews or untested workflows complete.
