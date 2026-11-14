# Two-developer module delivery plan

Updated 2026-10-26. Priority: ship more complete, independent modules, then deepen their optional connections. This is an ordered roadmap, not a promise of dates before scope and capacity are measured.

## Ownership

| Owner                         | New delivery sequence                                                                          | Existing maintenance              |
| ----------------------------- | ---------------------------------------------------------------------------------------------- | --------------------------------- |
| Shaeeg + Codex                | Sales → Purchase → Inventory → Accounting                                                      | Their existing backends and tests |
| OmarAlizada                   | HR → Appointments → Documents → Expenses                                                       | CRM, Helpdesk, Projects           |
| Shared, coordinated per issue | Foundation/contracts, composition, migrations, navigation, CI, locks and release configuration | One overlapping change at a time  |

Each owner delivers backend, frontend, migrations, tests and documentation for their module. Codex implements Shaeeg's track in this chat. Omar works independently in his own clone/chat. Neither developer should start work in the other's module without agreement. Review each other's PRs; do not make a permanent frontend/backend split.

The maintenance assignment does not require Omar to refactor CRM/Helpdesk/Projects before starting HR. Production-blocking regressions take priority; enhancements enter a separate backlog.

## Stage 0 — common starting point

- Publish the current modular application and team workflow as a reviewable baseline PR.
- Merge it to main, verify CI, enable branch protection and confirm both collaborators have write access.
- Start `codex/sales-orders` and `feature/omar/hr-directory` from that same main revision.
- Agree the first two issue scopes and any new shared contracts before coding. Reserve migration sequencing in the PR; do not preallocate revision numbers months ahead.

Until this baseline lands, do not start new module branches from remote main: it lacks the recent local application work.

## Stage 1 — two independent vertical slices

**Shaeeg/Codex: Sales.** Start with customer-linked quotations and draft sales orders, line items, quantities, exact money/currency, detail screens, totals and state transitions supported by the backend. Then finish conversion/confirmation/cancellation workflows and permissions. Use shared parties directly; CRM is optional. Sales must not require Inventory or Accounting to create and manage its own documents. Existing posting or handoff contracts do not prove a complete downstream integration.

**Omar: HR.** Start with employee directory, employment status, team/department, start date, and leave request/approve/reject/cancel flows. Restrict sensitive employee data by exact role; include date validation and an audit trail. Keep medical records, national identity documents, payroll, tax calculations, biometrics and hiring automation out of this first slice. A small useful HR module is preferable to an unfinished payroll system. Employee identity can reference a shared person; do not duplicate Foundation's customer/party model.

Accept each module independently using the definition of done in [CONTRIBUTING](../../CONTRIBUTING.md). Merge usable slices rather than waiting for both complete modules.

## Stage 2 — purchasing and scheduling

**Shaeeg/Codex: Purchase.** Vendor lookup, purchase orders and lines, totals, approval/confirmation/cancellation appropriate to existing contracts, receipt status and history. Purchase records remain usable without Inventory; optional receipt-to-stock behavior is a later explicit connector.

**Omar: Appointments.** Calendar/list, booking, owner, customer/person reference, time zone, rescheduling and cancellation. Define overlap rules and test them transactionally. No external calendar or email dependency for local booking. External sync is optional later.

## Stage 3 — stock and documents

**Shaeeg/Codex: Inventory.** Products, warehouses, stock availability, movements, transfers and controlled adjustments. Verify units, stock invariants, concurrency and tenant isolation. Purchase/Sales links must be optional and retry-safe; never infer a stock movement merely because an order exists.

**Omar: Documents.** Upload/download, folders or tags, description, archive and exact access rules using existing storage. Enforce size/type limits and safe download paths; test tenant isolation. No executable plugins, collaborative editor, signing or OCR in the first slice. Storage backup/restore must cover files and metadata. Optional links to another module cannot grant document access.

## Stage 4 — finance foundations and expenses

**Shaeeg/Codex: Accounting.** Finish account/period/journal/post/reverse interfaces around existing ledger invariants. Preserve exact decimals, balanced entries, closed-period and reversal rules. Tax/localization behavior requires its own verified scope; do not market full compliance from ledger tests alone.

**Omar: Expenses.** Draft/submit/approve/reject/reimburse tracking, categories, exact amounts/currencies and optional receipt attachments. Expense tracking must work without purchased Accounting or Documents. A future optional Accounting posting connector owns reconciliation and retry behavior. Recording reimbursement is not a bank transfer.

## Stage 5 — optional connections and paid pilot

Add explicit adapters for quote/order handoffs, purchase receipts to Inventory, Sales fulfillment, expense posting and project links as justified by customer workflows. Define versioned contracts, idempotency, authorization, disabled-module behavior and recovery before connecting them. Never import sibling implementations into business modules.

Run standalone and combined acceptance, upgrade and restore drills for the selected packages. Package and price only accepted modules. Keep operator-selected purchased modules, tenant consent and user permissions separate. Use a small Linux VPS, Python/PostgreSQL, HTTPS and SMTP when needed; Docker remains optional. Billing/licensing automation and external integrations are later projects, not prerequisites for adding every module.

## Ongoing cadence and scope control

- Keep one active module slice per person. Use issues for ideas; two developers do not need eight long-lived branches.
- Daily: fetch main, note shared-file/schema work in the PR, and raise contract questions early.
- At each PR: demonstrate a real workflow and the standalone case, review the other person's work, merge when current and green.
- At each module acceptance: update only that owner's mission log and its module guide, then start the next module.
- Reorder this sequence only when a real customer need or blocker justifies it. Keep both owners informed; avoid unrelated "cleanup" churn.
- Defer manufacturing, payroll, ecommerce, POS, AI agents, automation builders and complex tax localization until the above modules have clear customers and dependable basic workflows.

Conflicts cannot be eliminated by naming branches. Ownership, module-local files, stable shared contracts, small PRs and serial migration merges reduce them; review and up-to-date CI catch remaining integration mistakes.
